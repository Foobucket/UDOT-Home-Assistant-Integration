# Copyright 2026 - Foobucket

"""Interpret published flags and explicit schedule windows for Home Assistant."""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import islice
from typing import Any

from homeassistant.const import UnitOfLength, UnitOfSpeed, UnitOfTemperature
from homeassistant.util.unit_conversion import (
    BaseUnitConverter,
    DistanceConverter,
    SpeedConverter,
    TemperatureConverter,
)

from .records import (
    METRIC_TONNE,
    SHORT_TON,
    RoadWeightConverter,
    TrafficRecord,
    read_flag,
    read_number,
    read_restriction,
)

DETAIL_NESTING_LIMIT = 8
DETAIL_ITEM_LIMIT = 100
DETAIL_TEXT_LIMIT = 2048

# The feed cache stores documented UDOT measurements in U.S. units. Only the
# presentation changes between scopes using the same API key and feed snapshot.
_METRIC_UNITS: dict[str, tuple[str, type[BaseUnitConverter]]] = {
    UnitOfTemperature.FAHRENHEIT: (UnitOfTemperature.CELSIUS, TemperatureConverter),
    UnitOfSpeed.MILES_PER_HOUR: (UnitOfSpeed.KILOMETERS_PER_HOUR, SpeedConverter),
    UnitOfLength.FEET: (UnitOfLength.METERS, DistanceConverter),
    UnitOfLength.MILES: (UnitOfLength.KILOMETERS, DistanceConverter),
    SHORT_TON: (METRIC_TONNE, RoadWeightConverter),
}

_PRIVATE_FIELDS = frozenset({"authorization", "cookie", "credentials", "key", "password", "secret", "token"})
_PRIVATE_SUFFIXES = ("_key", "_password", "_secret", "_token")
_QUERY_CREDENTIAL = re.compile(
    r"(?i)([?&](?:api[_-]?key|key|access[_-]?token|token|password|secret)=)[^\s&\"'<>]+"
)


@dataclass(frozen=True, slots=True)
class ReportWindow:
    """A source's explicit, half-open time period in UTC."""

    title: str
    start: datetime
    end: datetime
    description: str = ""


def get_source_flag(value: object) -> bool | None:
    """Preserve both explicit false and unknown source flags."""
    return read_flag(value)


def get_aggregate_flag(records: Sequence[TrafficRecord], field: str) -> bool | None:
    """Prefer any explicit true; unknown values prevent an all-clear false."""
    is_unknown = False
    for record in records:
        flag = read_flag(record.attributes.get(field))
        if flag is True:
            return True
        is_unknown |= flag is None
    return None if is_unknown else False


def get_report_instant(value: object) -> datetime | None:
    """Interpret positive source Unix timestamps without inventing a date."""
    seconds = read_number(value)
    if seconds is None or seconds <= 0:
        return None
    # UDOT documents epoch seconds. Some date exports use epoch milliseconds.
    if seconds >= 100_000_000_000:
        seconds /= 1000
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except OverflowError, OSError, ValueError:
        return None


def _dated(title: str, start_value: object, end_value: object, description: str = "") -> ReportWindow | None:
    """Build a period only when both UTC endpoints are explicit and ordered."""
    start, end = get_report_instant(start_value), get_report_instant(end_value)
    if start is None or end is None or end <= start:
        return None
    return ReportWindow(title, start, end, description)


def _recurs(value: object) -> bool:
    """UDOT represents absent recurrence with null, empty collections or text."""
    if isinstance(value, str):
        return value.strip().casefold() not in {"", "false", "none", "no", "0", "non-recurring"}
    return bool(value)


def get_report_windows(record: TrafficRecord) -> tuple[ReportWindow, ...]:
    """Use dated restrictions or the explicit interval of a nonrecurring report."""
    fields = record.attributes
    restrictions = fields.get("traffic_restrictions")
    # The majority of reports carry no schedule. Avoid repeated date parsing
    # across the calendar, summaries, and per-incident timers in this case.
    if not restrictions and "start_date" not in fields and "start_time" not in fields:
        return ()
    windows = set()
    if isinstance(restrictions, tuple | list):
        for restriction in restrictions:
            if not isinstance(restriction, Mapping):
                continue
            details = []
            for key, label in (
                ("project_id", "Project"),
                ("description", "Description"),
                ("lanes_affected", "Lanes affected"),
                ("comment", "Comment"),
            ):
                value = restriction.get(key)
                if isinstance(value, (str, int)) and value:
                    details.append(f"{label}: {get_public_value(str(value))}")
            window = _dated(
                record.title,
                restriction.get("start_date"),
                restriction.get("end_date"),
                "\n".join(details)[:DETAIL_TEXT_LIMIT],
            )
            if window is not None:
                windows.add(window)
    if windows:
        return tuple(
            sorted(windows, key=lambda window: (window.start, window.end, window.title, window.description))
        )
    if _recurs(fields.get("recurrence")) or _recurs(fields.get("recurrence_schedules")):
        return ()
    if record.source == "alerts":
        interval = _dated(record.title, fields.get("start_time"), fields.get("end_time"))
    else:
        interval = _dated(
            record.title, fields.get("start_date"), fields.get("end_date") or fields.get("planned_end_date")
        )
    return (interval,) if interval is not None else ()


def get_report_phase(
    record: TrafficRecord, instant: datetime, *, windows: tuple[ReportWindow, ...] | None = None
) -> str:
    """Describe when the report applies without deciding whether a road is open."""
    if windows is None:
        windows = get_report_windows(record)
    if not windows:
        return "unknown"
    is_future = False
    for window in windows:
        if window.start <= instant < window.end:
            return "within_published_window"
        is_future |= instant < window.start
    return "scheduled" if is_future else "past_published_window"


def _can_publish(name: str) -> bool:
    """Keep credentials and unbounded line geometry out of textual details."""
    key = name.casefold()
    return (
        "url" not in key
        and "polyline" not in key
        and key not in {"geometry", "detour_geometry"}
        and key not in _PRIVATE_FIELDS
        and not key.endswith(_PRIVATE_SUFFIXES)
        and key not in {"apikey", "accesstoken"}
    )


def get_public_value(value: Any, *, depth: int = 0) -> Any:
    """Create bounded JSON-compatible detail with private field values removed."""
    if depth >= DETAIL_NESTING_LIMIT:
        return None
    if isinstance(value, Mapping):
        entries = (
            (name, item) for name, item in value.items() if isinstance(name, str) and _can_publish(name)
        )
        return {
            name: get_public_value(item, depth=depth + 1) for name, item in islice(entries, DETAIL_ITEM_LIMIT)
        }
    if isinstance(value, tuple | list):
        return [get_public_value(item, depth=depth + 1) for item in islice(value, DETAIL_ITEM_LIMIT)]
    if isinstance(value, str):
        return _QUERY_CREDENTIAL.sub(r"\1[redacted]", value[:DETAIL_TEXT_LIMIT])[:DETAIL_TEXT_LIMIT]
    # Home Assistant's JSON encoder accepts only 64-bit integers. Keep a
    # publisher's longer identifiers exact, including in nested attributes.
    if isinstance(value, int) and not -(2**63) <= value < 2**64:
        return str(value)[:DETAIL_TEXT_LIMIT]
    return value


def display_unit(unit: str, *, metric: bool) -> str:
    """Get the scope's unit for a known measurement, including unchanged percentages."""
    if metric and (conversion := _METRIC_UNITS.get(unit)):
        return conversion[0]
    return unit


def display_measurement(value: float, unit: str, *, metric: bool) -> tuple[float | None, str]:
    """Convert a confirmed reading, guarding JSON and HA states against overflow."""
    if metric and (conversion := _METRIC_UNITS.get(unit)):
        target, converter = conversion
        return read_number(converter.convert(value, unit, target)), target
    return value, unit


def public_readings(record: TrafficRecord, *, metric: bool) -> tuple[dict[str, Any], dict[str, str]]:
    """Convert only published, unit-bearing fields in a fresh, bounded copy of a report."""
    attributes: dict[str, Any] = get_public_value(record.attributes)
    units = {}
    for field, unit in record.measurement_units.items():
        if field in attributes:
            attributes[field], units[field] = display_measurement(attributes[field], unit, metric=metric)
    if record.source == "events":
        restrictions = attributes.get("restrictions")
        rows = enumerate(restrictions) if isinstance(restrictions, list) else ((None, restrictions),)
        for index, row in rows:
            if not isinstance(row, dict):
                continue
            prefix = "restrictions" if index is None else f"restrictions.{index}"
            # Only alter the already redacted, bounded public copy. Posted
            # instructions and unrecognized restrictions remain as issued.
            for field, raw in row.items():
                if (reading := read_restriction(field, raw)) is not None:
                    row[field], units[f"{prefix}.{field}"] = display_measurement(*reading, metric=metric)
    return attributes, units
