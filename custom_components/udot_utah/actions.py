# Copyright 2026 - Foobucket
"""Read the current scope snapshot without fetching or disclosing its search route."""

import json
from collections import Counter
from collections.abc import Mapping
from datetime import UTC, datetime
from functools import partial
from typing import Any

import probatio
from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import entity_registry as er

from .coordinator import ScopeFeed
from .definitions import DOMAIN, FEEDS
from .records import TrafficRecord
from .reports import get_aggregate_flag, get_public_value, get_report_phase, get_report_windows

# Leave space for counts, timestamps and the outer JSON objects on the response.
_RESPONSE_BYTES = 1024 * 1024 - 16 * 1024
_POSITION_LIMIT = 30_000
_BRIEF_LIMIT = 200
_MAP_LIMIT = 1500
type PublishedFeeds = Mapping[str, ScopeFeed]


def _detail(record: TrafficRecord, now: datetime) -> dict[str, Any]:
    # The dedicated map action carries linework. Duplicating encoded polylines here
    # crowds useful road and schedule fields out of notifications.
    attributes = {k: v for k, v in record.attributes.items() if "polyline" not in k}
    result = {
        "id": record.identifier,
        "title": record.title,
        "roadway": record.roadway,
        "direction": record.direction,
        "attributes": get_public_value(attributes),
    }
    if record.source == "events":
        result["phase"] = get_report_phase(record, now)
        result["published_windows"] = [
            {"title": w.title, "start": w.start.isoformat(), "end": w.end.isoformat()}
            for w in get_report_windows(record)[:_BRIEF_LIMIT]
        ]
    return result


def _size(item: dict) -> int:
    return len(json.dumps(item, ensure_ascii=True, separators=(",", ":"), allow_nan=False)) + 1


def get_briefing(data: PublishedFeeds, *, limit: int) -> ServiceResponse:
    """Keep full aggregate counts even if a caller's record or byte budget runs out."""
    now = datetime.now(UTC)
    sources = {}
    budget = _RESPONSE_BYTES
    for source, feed in data.items():
        rows = []
        if feed.is_available:
            for record in feed.matches[:limit]:
                if budget <= 0:
                    break
                item = _detail(record, now)
                size = _size(item)
                if size <= budget:
                    rows.append(item)
                    budget -= size
        summary = {
            "is_available": feed.is_available,
            "last_success": feed.snapshot.last_success.isoformat() if feed.snapshot.last_success else None,
            "error": feed.snapshot.error,
            "matching_records": len(feed.matches) if feed.is_available else None,
            "selected_records": len(feed.selected) if feed.is_available else None,
            "omitted_records": len(feed.matches) - len(rows) if feed.is_available else None,
            "records": rows,
        }
        if source == "events" and feed.is_available:
            summary["is_full_closure_reported"] = get_aggregate_flag(feed.matches, "is_full_closure")
            summary["event_phases"] = dict(Counter(get_report_phase(r, now) for r in feed.matches))
        sources[source] = summary
    return {"generated_at": now.isoformat(), "sources": sources}


def get_geojson(data: PublishedFeeds, *, limit: int) -> ServiceResponse:
    """Keep complete GeoJSON features. Never draw a truncated road as a valid line."""
    features = []
    unavailable = []
    omitted = 0
    budget, points_left = _RESPONSE_BYTES, _POSITION_LIMIT
    for source, feed in data.items():
        if not feed.is_available:
            unavailable.append(source)
            continue
        for record in feed.matches:
            lines = record.geometry
            if not lines and (record.latitude is None or record.longitude is None):
                continue
            positions = sum(map(len, lines)) if lines else 1
            if len(features) >= limit or positions > points_left or budget <= 0:
                omitted += 1
                continue
            if lines:
                # Service responses should contain arrays even before serialization.
                arrays = [[list(point) for point in line] for line in lines]
                geometry = (
                    {"type": "LineString", "coordinates": arrays[0]}
                    if len(arrays) == 1
                    else {"type": "MultiLineString", "coordinates": arrays}
                )
            else:
                geometry = {"type": "Point", "coordinates": [record.longitude, record.latitude]}
            feature = {
                "type": "Feature",
                "id": f"{source}:{record.identifier}",
                "geometry": geometry,
                "properties": {
                    "source": source,
                    "title": record.title,
                    "roadway": record.roadway,
                    "direction": record.direction,
                },
            }
            size = _size(feature)
            if size > budget:
                omitted += 1
                continue
            features.append(feature)
            budget -= size
            points_left -= positions
    return {
        "type": "FeatureCollection",
        "features": features,
        "omitted": omitted,
        "unavailable_feeds": unavailable,
    }


def get_report(data: PublishedFeeds, *, source: str, record_id: str) -> ServiceResponse:
    """Find a report by its change-event ID, including matches outside the entity cap."""
    feed = data[source]
    record = next((r for r in feed.matches if r.identifier == record_id), None) if feed.is_available else None
    result = {
        "source": source,
        "record_id": record_id,
        "is_available": feed.is_available,
        "found": record is not None,
        "record": None,
    }
    if record:
        item = _detail(record, datetime.now(UTC))
        if _size(item) > _RESPONSE_BYTES:
            # Keep the identity useful even when a single provider record exhausts the budget.
            item = {"id": record_id, "title": record.title, "details_omitted": True}
        result["record"] = item
    return result


def _error(key: str) -> ServiceValidationError:
    return ServiceValidationError(translation_domain=DOMAIN, translation_key=key)


@callback
def async_register_actions(hass: HomeAssistant) -> None:
    async def handle(call: ServiceCall) -> ServiceResponse:
        entry_id = call.data["config_entry_id"]
        entry = hass.config_entries.async_get_entry(entry_id)
        if not entry or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
            raise _error("scope_not_loaded")
        coordinator = entry.runtime_data
        if not coordinator.last_update_success:
            raise _error("scope_unavailable")
        lookup = call.service == "get_report"
        sources = [call.data["source"]] if lookup else call.data.get("sources", coordinator.sources)
        if not sources or any(s not in coordinator.sources for s in sources):
            raise _error("source_disabled")
        # Respect HA's per-entity read policy for user-initiated requests. A restricted
        # dashboard user must not be able to read another scope through a service call.
        if user_id := call.context.user_id:
            user = await hass.auth.async_get_user(user_id)
            if user is None:
                raise Unauthorized()
            if not user.permissions.access_all_entities(POLICY_READ):
                registry = er.async_get(hass)
                for source in sources:
                    entity_id = registry.async_get_entity_id(
                        "sensor", DOMAIN, f"{entry_id}:{source}:matching"
                    )
                    if not entity_id or not user.permissions.check_entity(entity_id, POLICY_READ):
                        raise Unauthorized()
        data = {s: coordinator.data[s] for s in sources}
        if lookup:
            fn = partial(get_report, data, source=call.data["source"], record_id=call.data["record_id"])
        else:
            reader = get_briefing if call.service == "get_briefing" else get_geojson
            fn = partial(reader, data, limit=call.data["limit"])
        return await hass.async_add_executor_job(fn)

    for name, maximum, default in (
        ("get_briefing", _BRIEF_LIMIT, 30),
        ("get_geojson", _MAP_LIMIT, 350),
        ("get_report", 0, 0),
    ):
        fields = {probatio.Required("config_entry_id"): str}
        if name == "get_report":
            fields.update(
                {
                    probatio.Required("source"): probatio.In(FEEDS),
                    probatio.Required("record_id"): probatio.All(str, probatio.Length(min=1, max=512)),
                }
            )
        else:
            fields.update(
                {
                    probatio.Optional("limit", default=default): probatio.All(
                        probatio.Coerce(int), probatio.Range(min=1, max=maximum)
                    ),
                    probatio.Optional("sources"): [probatio.In(FEEDS)],
                }
            )
        hass.services.async_register(
            DOMAIN, name, handle, schema=probatio.Schema(fields), supports_response=SupportsResponse.ONLY
        )
