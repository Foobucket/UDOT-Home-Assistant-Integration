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
from homeassistant.util.json import JsonArrayType, JsonObjectType

from .coordinator import ScopeFeed
from .definitions import DOMAIN, FEEDS
from .planner import plan_trips
from .records import MAX_IDENTIFIER_LENGTH, Geometry, TrafficRecord
from .reports import (
    ReportWindow,
    get_aggregate_flag,
    get_public_value,
    get_report_phase,
    get_report_windows,
    public_readings,
)
from .summaries import Trip, compare_trips, forecast, trip_summary

_MAX_RESPONSE_BYTES = 1024 * 1024
_RESPONSE_BYTES = _MAX_RESPONSE_BYTES - 16 * 1024
_MIN_ITEM_BYTES = 64  # Even an empty detail row uses this much space for its field names.
_IDENTIFIER_MAGNITUDE_LIMIT = 10**MAX_IDENTIFIER_LENGTH
_POSITION_LIMIT = 30_000
_BRIEF_LIMIT = 200
_MAP_LIMIT = 1500
type PublishedFeeds = Mapping[str, ScopeFeed]
type MapCandidate = tuple[TrafficRecord, Geometry, str | None]
type Schedule = tuple[str, tuple[ReportWindow, ...]]


def _detail(
    record: TrafficRecord, now: datetime, *, metric: bool, schedule: Schedule | None = None
) -> dict[str, Any]:
    """Keep public report fields and reuse any schedule parsed for the aggregate counts."""
    attributes, units = public_readings(record, metric=metric)
    result = {
        "id": record.identifier,
        "title": get_public_value(record.title),
        "roadway": get_public_value(record.roadway),
        "direction": get_public_value(record.direction),
        "attributes": attributes,
    }
    if units:
        result["measurement_units"] = units
    if record.source in ("events", "alerts"):
        if schedule is None:
            windows = get_report_windows(record)
            schedule = get_report_phase(record, now, windows=windows), windows
        result["phase"], windows = schedule
        result["published_windows"] = [
            {"title": get_public_value(w.title), "start": w.start.isoformat(), "end": w.end.isoformat()}
            for w in windows[:_BRIEF_LIMIT]
        ]
    return result


def _serialized_bytes(item: Mapping[str, object]) -> int:
    """Measure ASCII JSON, including the extra spacing used by ordinary encoders."""
    return len(json.dumps(item, ensure_ascii=True, allow_nan=False))


def _size(item: Mapping[str, object]) -> int:
    """Reserve the item plus its separator inside the response."""
    return _serialized_bytes(item) + 2


def _payload_budget(envelope: Mapping[str, object]) -> int:
    """Reserve the complete response envelope before adding records or features."""
    return min(_RESPONSE_BYTES, max(0, _MAX_RESPONSE_BYTES - _serialized_bytes(envelope)))


def _round_robin[T](groups: Iterable[Iterable[T]]) -> Iterator[T]:
    """Take one item per source in each round, keeping each source's order."""
    for turn in zip_longest(*groups):
        yield from (value for value in turn if value is not None)


def get_briefing(data: PublishedFeeds, *, limit: int, metric: bool = False) -> ServiceResponse:
    """Keep full aggregate counts even if a caller's record or byte budget runs out."""
    now = datetime.now(UTC)
    sources: dict[str, Any] = {}
    schedules: dict[str, Schedule] = {}
    for source, feed in data.items():
        summary: dict[str, Any] = {
            "is_available": feed.is_available,
            "last_success": feed.snapshot.last_success.isoformat() if feed.snapshot.last_success else None,
            "error": get_public_value(feed.snapshot.error),
            "matching_records": len(feed.matches) if feed.is_available else None,
            "selected_records": len(feed.selected) if feed.is_available else None,
            "omitted_records": len(feed.matches) if feed.is_available else None,
            "records": [],
        }
        if source == "events" and feed.is_available:
            phases: Counter[str] = Counter()
            for index, record in enumerate(feed.matches):
                windows = feed.schedule(record)
                phase = get_report_phase(record, now, windows=windows)
                phases[phase] += 1
                if index < limit:
                    schedules[record.identifier] = phase, windows[:_BRIEF_LIMIT]
            summary["event_phases"] = dict(phases)
            summary["is_full_closure_reported"] = get_aggregate_flag(feed.matches, "is_full_closure")
        sources[source] = summary
    response: JsonObjectType = {"generated_at": now.isoformat(), "sources": sources}

    budget = _payload_budget(response)
    candidates = _round_robin(islice(feed.matches, limit) for feed in data.values() if feed.is_available)
    for record in candidates:
        if budget < _MIN_ITEM_BYTES:
            break
        schedule = schedules.get(record.identifier) if record.source == "events" else None
        item = _detail(record, now, metric=metric, schedule=schedule)
        size = _size(item)
        if size <= budget:
            summary = sources[record.source]
            summary["records"].append(item)
            summary["omitted_records"] -= 1
            budget -= size
    return response


def _primary_features(feed: ScopeFeed) -> Iterator[MapCandidate]:
    """Yield reported lines or points, using only the reported fix for snowplows."""
    for record in feed.matches:
        is_plow = record.source == "snowplows"
        lines = () if is_plow else record.geometry
        if lines or (record.latitude is not None and record.longitude is not None):
            yield record, lines, "reported_position" if is_plow else None


def _extra_features(feed: ScopeFeed, source: str) -> Iterator[MapCandidate]:
    """Yield published supplemental lines for the selected matching records."""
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
    features: JsonArrayType = []
    unavailable: JsonArrayType = [source for source, feed in data.items() if not feed.is_available]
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
    response: JsonObjectType = {
        "type": "FeatureCollection",
        "features": features,
        # Reserve enough digits even if none of the eligible features fit.
        "omitted": sum(
            len(feed.matches) * (2 if requested_extras.get(source) else 1)
            for source, feed in available.items()
        ),
        "unavailable_feeds": unavailable,
        "unmapped": sum(
            len(feed.matches) - sum(1 for _ in _primary_features(feed)) for feed in available.values()
        ),
    }
    omitted = 0
    budget, points_left = _payload_budget(response), _POSITION_LIMIT
    for record, lines, role in candidates:
        if len(features) >= limit or not points_left or budget < _MIN_ITEM_BYTES:
            omitted += 1 + sum(1 for _ in candidates)
            break
        positions = sum(map(len, lines)) if lines else 1
        if positions > points_left:
            omitted += 1
            continue
        geometry: dict[str, Any]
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
        for field in ("location", "mp_start", "mp_end"):
            if isinstance(label := record.attributes.get(field), (str, float, int)):
                properties[field] = get_public_value(label)
        if role:
            properties["geometry_role"] = role
            if role != "reported_position":
                identifier = f"{role}:{identifier}"
        feature: JsonObjectType = {
            "type": "Feature",
            "id": identifier,
            "geometry": geometry,
            "properties": properties,
        }
        size = _size(feature)
        if size > budget:
            omitted += 1
            continue
        features.append(feature)
        budget -= size
        points_left -= positions
    response["omitted"] = omitted
    return response


def get_report(
    data: PublishedFeeds, *, source: str, record_id: str | int, metric: bool = False
) -> ServiceResponse:
    """Find a report by its change-event ID, including matches outside the entity cap."""
    record_id = _record_id(record_id)
    feed = data[source]
    record = next((r for r in feed.matches if r.identifier == record_id), None) if feed.is_available else None
    result: JsonObjectType = {
        "source": source,
        "record_id": record_id,
        "is_available": feed.is_available,
        "found": record is not None,
        "record": None,
    }
    if record:
        item = _detail(record, datetime.now(UTC), metric=metric)
        if _size(item) > _payload_budget(result):
            # Keep the identity useful even when a single provider record exhausts the budget.
            item = {"id": record.identifier, "title": item["title"], "details_omitted": True}
        result["record"] = item
    return result


def _error(key: str) -> ServiceValidationError:
    """Use the same translated scope errors in the UI and automations."""
    return ServiceValidationError(translation_domain=DOMAIN, translation_key=key)


def _record_id(value: object) -> str:
    """Accept UTF-8 IDs and bound native integers before converting them to text."""
    if type(value) is int and -_IDENTIFIER_MAGNITUDE_LIMIT < value < _IDENTIFIER_MAGNITUDE_LIMIT:
        value = str(value)
    if isinstance(value, str) and len(value) <= MAX_IDENTIFIER_LENGTH and (identifier := value.strip()):
        try:
            identifier.encode()
        except UnicodeEncodeError as err:
            raise probatio.Invalid("record_id must be valid UTF-8 text") from err
        return identifier
    raise probatio.Invalid(
        f"record_id must be a nonblank string or integer up to {MAX_IDENTIFIER_LENGTH} characters"
    )


def _departure(value: object) -> datetime:
    """Reject ambiguous local times, including repeated daylight-saving hours."""
    try:
        if isinstance(value, str) and len(value) <= 64:
            instant = datetime.fromisoformat(value)
            if instant.tzinfo and 2 <= instant.year <= 9998:
                return instant.astimezone(UTC)
    except ValueError, OverflowError:
        pass
    raise probatio.Invalid("Use an ISO 8601 departure with a UTC offset")


def _trip(hass: HomeAssistant, entry_id: str) -> Trip:
    """Check each entry separately, even when comparing several trips."""
    entry = hass.config_entries.async_get_entry(entry_id)
    if not entry or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
        raise _error("scope_not_loaded")
    coordinator = entry.runtime_data
    if not coordinator.last_update_success or not coordinator.data:
        raise _error("scope_unavailable")
    return Trip(coordinator.data, coordinator.scope, entry.options, coordinator.uses_metric)


def _minutes(value: object) -> int:
    """Accept whole minutes from either the number selector or an automation."""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    if type(value) is int and 0 <= value <= 720:
        return value
    raise probatio.Invalid("Use 0 to 720 whole minutes")


def _offsets(value: object) -> tuple[int, ...]:
    """The visual editor supplies text values. YAML can supply integers."""
    if not isinstance(value, list) or not 1 <= len(value) <= 3:
        raise probatio.Invalid("Choose one to three departure offsets")
    offsets = tuple(
        _minutes(int(v) if isinstance(v, str) and len(v) <= 3 and v.isdecimal() else v) for v in value
    )
    if len(set(offsets)) != len(offsets):
        raise probatio.Invalid("Use distinct departure offsets")
    return offsets


def _plan(
    trips: Mapping[str, Trip], now: datetime, departure: datetime, data: Mapping[str, Any]
) -> ServiceResponse:
    """Trim optional evidence before crossing Home Assistant's response budget."""
    response = plan_trips(
        trips,
        now,
        departure,
        data["language"],
        data.get("duration_minutes"),
        data.get("offsets", (0,)),
        data.get("record_id"),
    )
    # Preserve full counts and all requested times even with hostile, long Unicode identifiers.
    remaining = _serialized_bytes(response)
    for summary in response["trips"].values():
        plan = summary["plan"]
        for group in (*plan["evidence"].values(), *plan["choices"]):
            while group["records"] and remaining > _RESPONSE_BYTES:
                remaining -= _size(group["records"].pop()) - 2
                group["omitted_details"] += 1
    return response if len(trips) > 1 else next(iter(response["trips"].values()))


@callback
def async_register_actions(hass: HomeAssistant) -> None:
    """Register response-only scope reads with Home Assistant's administrator check."""

    async def handle(call: ServiceCall) -> ServiceResponse:
        """Capture the loaded scope's snapshot before building a response off the event loop."""
        now = datetime.now(UTC)
        departure = call.data.get("departure", now)
        planning = any(key in call.data for key in ("duration_minutes", "offsets", "record_id"))
        if call.service == "compare_trips":
            picked = [call.data[f"trip_{i}"] for i in range(1, 5) if f"trip_{i}" in call.data]
            ids = call.data.get("config_entry_ids", picked)
            if (picked and "config_entry_ids" in call.data) or len(set(ids)) != len(ids) or len(ids) < 2:
                raise _error("distinct_trips")
            trips = {key: _trip(hass, key) for key in ids}
            if planning:
                return await hass.async_add_executor_job(_plan, trips, now, departure, call.data)
            return await hass.async_add_executor_job(
                compare_trips, trips, now, departure, call.data["language"]
            )
        trip = _trip(hass, call.data["config_entry_id"])
        lookup = call.service == "get_report"
        sources = [call.data["source"]] if lookup else call.data.get("sources", trip.feeds)
        if call.service == "get_forecast":
            sources = ["forecast"]
        if not sources or any(s not in trip.feeds for s in sources):
            raise _error("source_disabled")
        data = {s: trip.feeds[s] for s in sources}
        if call.service == "get_forecast":
            return await hass.async_add_executor_job(
                forecast, data["forecast"], call.data["limit"], call.data.get("record_id")
            )
        if call.service == "get_trip_summary":
            selected = Trip(data, trip.scope, trip.options, trip.metric)
            if planning:
                return await hass.async_add_executor_job(
                    _plan, {call.data["config_entry_id"]: selected}, now, departure, call.data
                )
            return await hass.async_add_executor_job(
                trip_summary, selected, now, departure, call.data["language"]
            )
        if lookup:
            fn = partial(
                get_report,
                data,
                source=call.data["source"],
                record_id=call.data["record_id"],
                metric=trip.metric,
            )
        elif call.service == "get_geojson":
            fn = partial(
                get_geojson,
                data,
                limit=call.data["limit"],
                include_plow_trails=call.data["include_plow_trails"],
                include_detours=call.data["include_detours"],
            )
        else:
            fn = partial(get_briefing, data, limit=call.data["limit"], metric=trip.metric)
        return await hass.async_add_executor_job(fn)

    for name, maximum, default in (
        ("get_briefing", _BRIEF_LIMIT, 30),
        ("get_geojson", _MAP_LIMIT, 350),
        ("get_report", 0, 0),
        ("get_trip_summary", 0, 0),
        ("compare_trips", 0, 0),
        ("get_forecast", _BRIEF_LIMIT, 100),
    ):
        fields: dict[object, object] = {probatio.Required("config_entry_id"): str}
        if name in ("compare_trips", "get_trip_summary"):
            if name == "compare_trips":
                fields = {
                    **{probatio.Optional(f"trip_{i}"): str for i in range(1, 5)},
                    probatio.Optional("config_entry_ids"): probatio.All([str], probatio.Length(min=2, max=4)),
                }
            else:
                fields[probatio.Optional("sources")] = [probatio.In(FEEDS)]
                fields[probatio.Optional("record_id")] = _record_id
            fields[probatio.Optional("language", default="en")] = probatio.In(["en", "es"])
            fields[probatio.Optional("departure")] = _departure
            fields[probatio.Optional("duration_minutes")] = _minutes
            fields[probatio.Optional("offsets")] = _offsets
        elif name == "get_report":
            fields.update(
                {
                    probatio.Required("source"): probatio.In(FEEDS),
                    probatio.Required("record_id"): _record_id,
                }
            )
        else:
            fields.update(
                {
                    probatio.Optional("limit", default=default): probatio.All(
                        probatio.Coerce(int), probatio.Range(min=1, max=maximum)
                    ),
                }
            )
            if name == "get_forecast":
                fields[probatio.Optional("record_id")] = _record_id
            else:
                fields[probatio.Optional("sources")] = [probatio.In(FEEDS)]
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
