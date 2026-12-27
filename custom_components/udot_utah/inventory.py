# Copyright 2026 - Foobucket

"""Estimate a new scope's entity registry footprint without loading entity platforms."""

from collections.abc import Iterator, Mapping
from math import isfinite

from yarl import URL

from .entities import OPTIONAL_READINGS, STATE_TEXT_LIMIT
from .records import STATION_MEASUREMENT_UNITS, TrafficRecord
from .reports import get_public_value
from .scope import Scope

_TRIP_COUNTS = {"events": 2, "weatherstations": 3, "mountainpasses": 2, "snowplows": 2}
MAX_URL_LENGTH = 4096
_IMAGE_HOSTS = frozenset({"www.udottraffic.utah.gov", "udottraffic.utah.gov"})


def snapshot_address(value: object, relative_to: URL | None = None) -> URL | None:
    """Accept only approved HTTPS origins, including each redirect target."""
    if not isinstance(value, str) or not 0 < len(value) <= MAX_URL_LENGTH:
        return None
    if "\\" in value or any(
        character.isspace() or ord(character) < 32 or ord(character) == 127 for character in value
    ):
        return None
    try:
        url = URL(value)
        if relative_to is not None:
            url = relative_to.join(url)
        if (
            url.scheme == "https"
            and url.host in _IMAGE_HOSTS
            and url.port == 443
            and "@" not in url.raw_authority
            and not url.raw_query_string
            and not url.raw_fragment
        ):
            return url
    except ValueError:
        return None
    return None


def view_source(view: Mapping[str, object]) -> tuple[str, URL | None]:
    """Apply one policy to the preview, picker and published entity."""
    status = view.get("status")
    if not isinstance(status, str) or status.strip().casefold() != "enabled":
        return "disabled_view", None
    address = snapshot_address(view.get("url"))
    return ("available" if address else "unsupported_view"), address


def view_problems(record: TrafficRecord, requested: tuple[str, ...]) -> Iterator[tuple[str, str]]:
    """Identify lost views by ID. A pin with no view list follows the whole location."""
    views = {v["id"]: v for v in record.attributes.get("views", ())}
    if not requested and not views:
        yield "", "missing_view"
    for view in requested:
        status = view_source(views[view])[0] if view in views else "missing_view"
        if status != "available":
            yield view, status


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
