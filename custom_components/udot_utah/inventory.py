# Copyright 2026 - Foobucket

"""Estimate a new scope's entity registry footprint without loading entity platforms."""

from math import isfinite

from .entities import OPTIONAL_READINGS, STATE_TEXT_LIMIT
from .records import STATION_MEASUREMENT_UNITS, TrafficRecord
from .reports import get_public_value
from .scope import Scope

_TRIP_COUNTS = {"events": 2, "weatherstations": 3, "mountainpasses": 2, "snowplows": 2}


def measurement_value(record: TrafficRecord, field: str) -> int | float | None:
    """Validate a normalized reading while preserving explicit numerical zeroes."""
    if record.source == "weatherstations" and field not in record.measurement_units:
        return None
    value = record.attributes.get(field)
    if type(value) is not int and (not isinstance(value, float) or not isfinite(value)):
        return None
    return value if field not in {"car_stalls", "truck_stalls"} or value >= 0 else None


def as_text(value: object) -> str | None:
    """Expose a supplied scalar as text without inferring a unit or numeric state."""
    if isinstance(value, str):
        return get_public_value(value.strip())[:STATE_TEXT_LIMIT] or None
    if type(value) is int or isinstance(value, float) and isfinite(value):
        return str(value)
    return None


def entity_count(scope: Scope, source: str, selected: tuple[TrafficRecord, ...], trip_summaries: bool) -> int:
    """Count all registry entries, including optional fields, before any user overrides."""
    # Each feed contributes connectivity, a matching count and a last-success timestamp.
    total = 3
    if source in {"alerts", "events"}:
        total += 2  # Calendar and aggregate importance or full-closure flag.
    if source == "events":
        total += 1 + len(selected)  # Event presence and individual closure flags.
    if trip_summaries:
        total += _TRIP_COUNTS.get(source, 0)
    for record in selected:
        if (record.latitude is not None and record.longitude is not None) or (
            record.geometry and source != "snowplows"
        ):
            total += 1
        if source == "cameras":
            requested = scope.views_for(record.identifier)
            total += sum(
                not requested or str(view["id"]) in requested for view in record.attributes.get("views", ())
            )
            continue
        total += 1  # One report sensor per selected record on the remaining feeds.
        if source == "weatherstations":
            total += sum(measurement_value(record, key) is not None for key in STATION_MEASUREMENT_UNITS)
        elif source == "restareas":
            total += sum(measurement_value(record, key) is not None for key in ("car_stalls", "truck_stalls"))
        total += sum(
            as_text(record.attributes.get(key)) is not None for key in OPTIONAL_READINGS.get(source, ())
        )
    return total
