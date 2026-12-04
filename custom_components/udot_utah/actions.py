# Copyright 2026 - Foobucket
"""Read the current scope snapshot without fetching or disclosing its search route."""

import json
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping
from datetime import UTC, datetime
from functools import partial
from itertools import chain, islice, zip_longest
from typing import Any

import probatio
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.service import async_register_admin_service

from .coordinator import ScopeFeed
from .definitions import DOMAIN, FEEDS
from .records import Geometry, TrafficRecord
from .reports import get_aggregate_flag, get_public_value, get_report_phase, get_report_windows

# Leave space for counts, timestamps and the outer JSON objects on the response.
_RESPONSE_BYTES = 1024 * 1024 - 16 * 1024
_MIN_ITEM_BYTES = 64  # Even an empty detail row uses this much space for its field names.
_POSITION_LIMIT = 30_000
_BRIEF_LIMIT = 200
_MAP_LIMIT = 1500
type PublishedFeeds = Mapping[str, ScopeFeed]
type MapCandidate = tuple[TrafficRecord, Geometry, str | None]


def _detail(record: TrafficRecord, now: datetime) -> dict[str, Any]:
    # The dedicated map action carries linework. Duplicating encoded polylines here
    # crowds useful road and schedule fields out of notifications.
    attributes = {
        key: value
        for key, value in record.attributes.items()
        if "polyline" not in key and key != "detour_geometry"
    }
    result = {
        "id": record.identifier,
        "title": get_public_value(record.title),
        "roadway": get_public_value(record.roadway),
        "direction": get_public_value(record.direction),
        "attributes": get_public_value(attributes),
    }
    if record.source in ("events", "alerts"):
        result["phase"] = get_report_phase(record, now)
        result["published_windows"] = [
            {"title": get_public_value(w.title), "start": w.start.isoformat(), "end": w.end.isoformat()}
            for w in get_report_windows(record)[:_BRIEF_LIMIT]
        ]
    return result


def _size(item: dict) -> int:
    return len(json.dumps(item, ensure_ascii=True, separators=(",", ":"), allow_nan=False)) + 1


def _round_robin[T](groups: Iterable[Iterable[T]]) -> Iterator[T]:
    """Take one item per source in each round, keeping each source's order."""
    for turn in zip_longest(*groups):
        yield from (value for value in turn if value is not None)


def get_briefing(data: PublishedFeeds, *, limit: int) -> ServiceResponse:
    """Keep full aggregate counts even if a caller's record or byte budget runs out."""
    now = datetime.now(UTC)
    rows: dict[str, list[dict[str, Any]]] = {source: [] for source in data}
    budget = _RESPONSE_BYTES
    candidates = _round_robin(islice(feed.matches, limit) for feed in data.values() if feed.is_available)
    for record in candidates:
        if budget < _MIN_ITEM_BYTES:
            break
        item = _detail(record, now)
        size = _size(item)
        if size <= budget:
            rows[record.source].append(item)
            budget -= size

    sources = {}
    for source, feed in data.items():
        records = rows[source]
        summary = {
            "is_available": feed.is_available,
            "last_success": feed.snapshot.last_success.isoformat() if feed.snapshot.last_success else None,
            "error": feed.snapshot.error,
            "matching_records": len(feed.matches) if feed.is_available else None,
            "selected_records": len(feed.selected) if feed.is_available else None,
            "omitted_records": len(feed.matches) - len(records) if feed.is_available else None,
            "records": records,
        }
        if source == "events" and feed.is_available:
            summary["is_full_closure_reported"] = get_aggregate_flag(feed.matches, "is_full_closure")
            summary["event_phases"] = dict(Counter(get_report_phase(r, now) for r in feed.matches))
        sources[source] = summary
    return {"generated_at": now.isoformat(), "sources": sources}


def _primary_features(feed: ScopeFeed) -> Iterator[MapCandidate]:
    for record in feed.matches:
        is_plow = record.source == "snowplows"
        lines = () if is_plow else record.geometry
        if lines or (record.latitude is not None and record.longitude is not None):
            yield record, lines, "reported_position" if is_plow else None


def _extra_features(feed: ScopeFeed, source: str) -> Iterator[MapCandidate]:
    for record in feed.matches:
        if source == "snowplows":
            if record.geometry:
                yield record, record.geometry, "reported_trail"
        elif lines := record.attributes.get("detour_geometry"):
            yield record, lines, "reported_detour"


def get_geojson(
    data: PublishedFeeds, *, limit: int, include_plow_trails: bool = False, include_detours: bool = False
) -> ServiceResponse:
    """Keep complete GeoJSON features. Never draw a truncated road as a valid line."""
    features = []
    unavailable = [source for source, feed in data.items() if not feed.is_available]
    available = {source: feed for source, feed in data.items() if feed.is_available}
    requested_extras = {"snowplows": include_plow_trails, "events": include_detours}
    candidates = chain(
        _round_robin(_primary_features(feed) for feed in available.values()),
        _round_robin(
            _extra_features(feed, source)
            for source, feed in available.items()
            if requested_extras.get(source)
        ),
    )
    omitted = 0
    budget, points_left = _RESPONSE_BYTES, _POSITION_LIMIT
    for record, lines, role in candidates:
        if len(features) >= limit or not points_left or budget < _MIN_ITEM_BYTES:
            omitted += 1 + sum(1 for _ in candidates)
            break
        positions = sum(map(len, lines)) if lines else 1
        if positions > points_left:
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
        identifier = f"{record.source}:{record.identifier}"
        properties = {
            "source": record.source,
            "title": get_public_value(record.title),
            "roadway": get_public_value(record.roadway),
            "direction": get_public_value(record.direction),
        }
        if role:
            properties["geometry_role"] = role
            if role != "reported_position":
                identifier = f"{role}:{identifier}"
        feature = {"type": "Feature", "id": identifier, "geometry": geometry, "properties": properties}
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
            item = {"id": record_id, "title": get_public_value(record.title), "details_omitted": True}
        result["record"] = item
    return result


def _error(key: str) -> ServiceValidationError:
    return ServiceValidationError(translation_domain=DOMAIN, translation_key=key)


def _record_id(value: object) -> str:
    """Accept the native integers produced when Home Assistant renders numeric IDs."""
    if type(value) is int:
        try:
            return str(value)
        except ValueError as err:
            raise probatio.Invalid("record_id is too long") from err
    if isinstance(value, str) and (identifier := value.strip()):
        return identifier
    raise probatio.Invalid("record_id must be a nonblank string or integer")


@callback
def async_register_actions(hass: HomeAssistant) -> None:
    async def handle(call: ServiceCall) -> ServiceResponse:
        entry_id = call.data["config_entry_id"]
        entry = hass.config_entries.async_get_entry(entry_id)
        if not entry or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
            raise _error("scope_not_loaded")
        coordinator = entry.runtime_data
        if not coordinator.last_update_success or not coordinator.data:
            raise _error("scope_unavailable")
        lookup = call.service == "get_report"
        sources = [call.data["source"]] if lookup else call.data.get("sources", coordinator.sources)
        if not sources or any(s not in coordinator.sources for s in sources):
            raise _error("source_disabled")
        data = {s: coordinator.data[s] for s in sources}
        if lookup:
            fn = partial(get_report, data, source=call.data["source"], record_id=call.data["record_id"])
        elif call.service == "get_geojson":
            fn = partial(
                get_geojson,
                data,
                limit=call.data["limit"],
                include_plow_trails=call.data["include_plow_trails"],
                include_detours=call.data["include_detours"],
            )
        else:
            fn = partial(get_briefing, data, limit=call.data["limit"])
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
                    probatio.Required("record_id"): probatio.All(_record_id, probatio.Length(min=1, max=512)),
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
        if name == "get_geojson":
            fields[probatio.Optional("include_plow_trails", default=False)] = bool
            fields[probatio.Optional("include_detours", default=False)] = bool
        # Detail and geometry cover every matching record, including ones without an
        # entity. HA's admin boundary authorizes the entire scoped response.
        async_register_admin_service(
            hass,
            DOMAIN,
            name,
            handle,
            schema=probatio.Schema(fields),
            supports_response=SupportsResponse.ONLY,
        )
