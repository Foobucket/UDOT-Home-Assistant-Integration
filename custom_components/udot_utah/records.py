# Copyright 2026 - Foobucket

"""Read the documented JSON feeds into immutable geographic reports."""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from html import unescape
from itertools import batched
from math import isfinite
from types import MappingProxyType
from typing import Any

from homeassistant.const import PERCENTAGE, UnitOfLength, UnitOfSpeed, UnitOfTemperature
from homeassistant.util.unit_conversion import (
    BaseUnitConverter,
    DistanceConverter,
    SpeedConverter,
    TemperatureConverter,
)

from .definitions import FEEDS

type Coordinate = tuple[float, float]
type Geometry = tuple[tuple[Coordinate, ...], ...]

MAX_RECORDS = 50_000
# Bound identities used in URLs, actions, events, and Home Assistant registries.
MAX_IDENTIFIER_LENGTH = 256
_IDENTIFIER_MAGNITUDE_LIMIT = 10**MAX_IDENTIFIER_LENGTH
MAX_POINTS_PER_RECORD = 10_000
# Limit the expanded in-memory data independently of wire and per-row limits.
MAX_FEED_POINTS = 500_000
MAX_FEED_VIEWS = 20_000
MAX_FEED_WINDOWS = 50_000
MAX_FIELD_DEPTH = 20
MAX_REJECTED_ROWS = 25
ACCEPTED_ROWS_PER_REJECTION = 20
COORDINATE_SCALE = 100_000

_FIELD_CASE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_FIELD_SEPARATOR = re.compile(r"[^a-z0-9]+")
_SIGN_BREAK = re.compile(r"<br\s*/?\s*>", re.IGNORECASE)
_SIGN_TAG = re.compile(r"</?msg\s*>", re.IGNORECASE)
_UNIT_READING = re.compile(r"([+-]?(?:[\d,]+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)\s*([^\d\s].*)", re.IGNORECASE)
_FEET_AND_INCHES = re.compile(
    r"""(\d+)\s*(?:ft\.?|feet|foot|['′])\s*(?:[-–]\s*)?(\d{1,2}(?:\.\d+)?)\s*(?:in\.?|inch(?:es)?|["″])""",
    re.IGNORECASE,
)
_GROUPED_READING = re.compile(r"[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_FLAG_FIELDS = frozenset({"is_full_closure", "high_importance", "send_notification"})
_TIME_FIELDS = frozenset(
    {"last_updated", "reported", "start_date", "planned_end_date", "end_date", "start_time", "end_time"}
)
_LABEL_FIELDS = {
    "alerts": ("message",),
    "cameras": ("location", "roadway"),
    "events": ("name", "description", "location", "roadway_name"),
    "forecast": ("roadway",),
    "messagesigns": ("name", "roadway"),
    "mountainpasses": ("name", "roadway"),
    "restareas": ("name", "location"),
    "roadconditions": ("roadway_name",),
    "snowplows": ("name",),
    "weatherstations": ("station_name",),
}


@dataclass(frozen=True, slots=True)
class _Quantity:
    """Describe the published unit and recognized source units for one dimension."""

    unit: str
    source_units: Mapping[str, str]
    converter: type[BaseUnitConverter] | None = None


_TEMPERATURE = _Quantity(
    UnitOfTemperature.FAHRENHEIT,
    {
        "°f": UnitOfTemperature.FAHRENHEIT,
        "f": UnitOfTemperature.FAHRENHEIT,
        "fahrenheit": UnitOfTemperature.FAHRENHEIT,
        "°c": UnitOfTemperature.CELSIUS,
        "c": UnitOfTemperature.CELSIUS,
        "celsius": UnitOfTemperature.CELSIUS,
    },
    TemperatureConverter,
)
_SPEED = _Quantity(
    UnitOfSpeed.MILES_PER_HOUR,
    {
        "mph": UnitOfSpeed.MILES_PER_HOUR,
        "mi/h": UnitOfSpeed.MILES_PER_HOUR,
        "km/h": UnitOfSpeed.KILOMETERS_PER_HOUR,
        "kph": UnitOfSpeed.KILOMETERS_PER_HOUR,
        "m/s": UnitOfSpeed.METERS_PER_SECOND,
    },
    SpeedConverter,
)
_LENGTH_UNITS = {
    "mi": UnitOfLength.MILES,
    "mile": UnitOfLength.MILES,
    "miles": UnitOfLength.MILES,
    "ft": UnitOfLength.FEET,
    "foot": UnitOfLength.FEET,
    "feet": UnitOfLength.FEET,
    "in": UnitOfLength.INCHES,
    "inch": UnitOfLength.INCHES,
    "inches": UnitOfLength.INCHES,
    "cm": UnitOfLength.CENTIMETERS,
    "km": UnitOfLength.KILOMETERS,
    "m": UnitOfLength.METERS,
    "meter": UnitOfLength.METERS,
    "meters": UnitOfLength.METERS,
    "metre": UnitOfLength.METERS,
    "metres": UnitOfLength.METERS,
}
SHORT_TON = "short ton"
METRIC_TONNE = "t"


class RoadWeightConverter(BaseUnitConverter):
    """Convert U.S. road weight limits measured in 2,000-pound short tons."""

    UNIT_CLASS = "road weight"
    # One short ton is exactly 2,000 pounds or 907.18474 kilograms.
    _UNIT_CONVERSION: dict[str | None, float] = {
        SHORT_TON: 1.0,
        METRIC_TONNE: 0.90718474,
        "lb": 2000.0,
        "kg": 907.18474,
    }
    VALID_UNITS = set(_UNIT_CONVERSION)


_RESTRICTION_LENGTH = _Quantity(UnitOfLength.FEET, _LENGTH_UNITS, DistanceConverter)
_EVENT_RESTRICTIONS = {
    "width": _RESTRICTION_LENGTH,
    "height": _RESTRICTION_LENGTH,
    "length": _RESTRICTION_LENGTH,
    "speed": _SPEED,
    "weight": _Quantity(
        SHORT_TON,
        {
            "ton": SHORT_TON,
            "tons": SHORT_TON,
            "shortton": SHORT_TON,
            "shorttons": SHORT_TON,
            "uston": SHORT_TON,
            "ustons": SHORT_TON,
            "t": METRIC_TONNE,
            "tonne": METRIC_TONNE,
            "tonnes": METRIC_TONNE,
            "metricton": METRIC_TONNE,
            "metrictons": METRIC_TONNE,
            "lb": "lb",
            "lbs": "lb",
            "kg": "kg",
        },
        RoadWeightConverter,
    ),
}


_HUMIDITY = _Quantity(PERCENTAGE, {"%": PERCENTAGE, "percent": PERCENTAGE})
_STATION_QUANTITIES = {
    "air_temperature": _TEMPERATURE,
    "surface_temp": _TEMPERATURE,
    "relative_humidity": _HUMIDITY,
    "wind_speed_avg": _SPEED,
    "wind_speed_gust": _SPEED,
}
STATION_MEASUREMENT_UNITS = MappingProxyType(
    {field: quantity.unit for field, quantity in _STATION_QUANTITIES.items()}
)
# UDOT's MountainPasses and WeatherStations map popups label the bare readings
# in its API. Keep those source units here so every scope shares one snapshot.
_WEATHER_QUANTITIES = {
    "weatherstations": {
        **_STATION_QUANTITIES,
        "dewpoint_temp": _TEMPERATURE,
        "sub_surface_temp": _TEMPERATURE,
    },
    "mountainpasses": {
        "relative_humidity": _HUMIDITY,
        "air_temperature": _TEMPERATURE,
        "surface_temp": _TEMPERATURE,
        "wind_speed": _SPEED,
        "wind_gust": _SPEED,
        "visibility": _Quantity(UnitOfLength.MILES, _LENGTH_UNITS, DistanceConverter),
        "max_elevation": _Quantity(UnitOfLength.FEET, _LENGTH_UNITS, DistanceConverter),
    },
}


class MalformedFeed(ValueError):
    """The candidate response is incomplete and cannot replace a good snapshot."""

    def __init__(self, message: str, *, row_count: int | None = None, rejected_rows: int = 0) -> None:
        """Carry only counts out of an unacceptably malformed feed."""
        super().__init__(message)
        self.row_count = row_count
        self.rejected_rows = rejected_rows


@dataclass(frozen=True, slots=True)
class ParsedFeed:
    """Keep valid rows and disclose how many upstream rows could not be used."""

    records: tuple[TrafficRecord, ...]
    row_count: int
    rejected_rows: int


def _immutable(value: Any) -> Any:
    """Protect explicitly constructed records as well as source-parsed records."""
    if isinstance(value, MappingProxyType):
        return value
    if isinstance(value, Mapping):
        return MappingProxyType({name: _immutable(item) for name, item in value.items()})
    if isinstance(value, list | tuple):
        return tuple(map(_immutable, value))
    return value


@dataclass(frozen=True, slots=True)
class TrafficRecord:
    """Stable provider identity, location and source fields from one feed.

    Geometry uses longitude-latitude tuples with at least two vertices per
    line. A line-only report has no point. Snowplow latitude and longitude
    always describe its reported current fix.
    """

    source: str
    identifier: str
    title: str
    latitude: float | None
    longitude: float | None
    roadway: str | None
    direction: str | None
    geometry: Geometry
    # Source details participate in equality, but immutable mappings aren't hashable.
    attributes: Mapping[str, Any] = field(hash=False)
    measurement_units: Mapping[str, str] = field(default_factory=dict, hash=False)
    alias_conflicts: int = field(default=0, compare=False, repr=False)

    def __post_init__(self) -> None:
        """Protect shared source attributes and measurement units from mutation."""
        object.__setattr__(self, "attributes", _immutable(self.attributes))
        object.__setattr__(self, "measurement_units", MappingProxyType(dict(self.measurement_units)))


def read_number(value: object) -> float | None:
    """Read finite JSON numbers or their documented textual representations."""
    if isinstance(value, bool) or not isinstance(value, int | float | str):
        return None
    try:
        parsed = float(value)
    except ValueError, OverflowError:
        return None
    return parsed if isfinite(parsed) else None


def read_flag(value: object) -> bool | None:
    """Recognize explicit flag values without interpreting general truthiness."""
    if type(value) is bool:
        return value
    if type(value) is int:
        return {0: False, 1: True}.get(value)
    if isinstance(value, str):
        return {"0": False, "1": True, "false": False, "true": True}.get(value.strip().casefold())
    return None


def _field_name(key: str) -> str:
    """Normalize provider casing, including names such as ID and MPStart."""
    return _FIELD_SEPARATOR.sub("_", _FIELD_CASE.sub("_", key).casefold()).strip("_")


def _is_utf8_text(text: str) -> bool:
    """Exclude lone escaped surrogates that HA cannot serialize as UTF-8."""
    if not text.isascii():
        try:
            text.encode("utf-8")
        except UnicodeEncodeError:
            return False
    return True


def _field_value(value: Any, key: str, depth: int) -> Any:
    """Keep source scalar fields, immutable containers, and explicit flag values."""
    if depth > MAX_FIELD_DEPTH:
        raise MalformedFeed("UDOT returned excessively nested record details")
    if isinstance(value, str) and not _is_utf8_text(value):
        raise MalformedFeed("UDOT returned invalid Unicode text")
    if key in _FLAG_FIELDS:
        return read_flag(value)
    if isinstance(value, dict):
        fields: dict[str, Any] = {}
        for raw_key, item in value.items():
            if not isinstance(raw_key, str) or not _is_utf8_text(raw_key):
                raise MalformedFeed("UDOT returned an invalid record field name")
            name = _field_name(raw_key)
            normalized = _field_value(item, name, depth + 1)
            if not name or (name in fields and fields[name] != normalized):
                raise MalformedFeed("UDOT returned ambiguous record fields")
            fields[name] = normalized
        return MappingProxyType(fields)
    if isinstance(value, list):
        return tuple(_field_value(item, "", depth + 1) for item in value)
    if isinstance(value, float) and not isfinite(value):
        raise MalformedFeed("UDOT returned an invalid numeric field")
    if key in _TIME_FIELDS and isinstance(value, str) and (seconds := read_number(value)) is not None:
        return int(seconds) if seconds.is_integer() else seconds
    return value


def _label(fields: Mapping[str, Any], *keys: str) -> str | None:
    """Select the first nonblank published label."""
    for key in keys:
        text = fields.get(key)
        if isinstance(text, str) and (label := text.strip()):
            return label
    return None


def _provider_id(value: object) -> str | None:
    """Accept bounded integer and textual IDs, including zero and negatives."""
    if type(value) is int and abs(value) < _IDENTIFIER_MAGNITUDE_LIMIT:
        identifier = str(value)
    elif isinstance(value, str):
        identifier = value.strip()
    else:
        return None
    # Public IDs also become registry keys. Refuse URL-like or control-bearing
    # fields here so no entity, button, event or picker can publish them.
    if not identifier.isprintable() or "?" in identifier or "://" in identifier:
        return None
    return identifier if 0 < len(identifier) <= MAX_IDENTIFIER_LENGTH and _is_utf8_text(identifier) else None


def _record_id(fields: Mapping[str, Any]) -> str | None:
    """Keep provider IDs stable and only use a source ID with its namespace."""
    if (reported_id := fields.get("id")) not in (None, ""):
        return _provider_id(reported_id)
    upstream = _provider_id(fields.get("source_id"))
    agency = _label(fields, "source", "organization")
    if upstream is None or agency is None or len(agency) + len(upstream) + 1 > MAX_IDENTIFIER_LENGTH:
        return None
    return _provider_id(f"{agency}:{upstream}")


def _raw_record_id(raw: Mapping[str, Any]) -> str | None:
    """Recover a rejected row's identity only when its original ID is unambiguous."""
    fields: dict[str, object] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or (name := _field_name(key)) not in {
            "id",
            "source_id",
            "source",
            "organization",
        }:
            continue
        if name in fields and fields[name] != value:
            return None
        fields[name] = value
    return _record_id(fields)


def _coordinates(lon_value: object, lat_value: object) -> Coordinate | None:
    """Validate a fully reported WGS84 fix and leave missing fixes unknown."""
    lon, lat = read_number(lon_value), read_number(lat_value)
    if lon_value not in (None, "") and (lon is None or not -180 <= lon <= 180):
        raise MalformedFeed("UDOT supplied an invalid longitude")
    if lat_value not in (None, "") and (lat is None or not -90 <= lat <= 90):
        raise MalformedFeed("UDOT supplied an invalid latitude")
    return (lon, lat) if lon is not None and lat is not None else None


def _encoded_deltas(polyline: str) -> Iterator[int]:
    """Yield signed precision-five deltas from Google's polyline format."""
    shift = encoded = 0
    for symbol in polyline:
        bits = ord(symbol) - 63
        if not 0 <= bits < 64 or shift > 30:
            raise MalformedFeed("UDOT supplied an invalid polyline symbol")
        encoded |= (bits & 31) << shift
        if bits < 32:
            yield (encoded >> 1) ^ -(encoded & 1)
            shift = encoded = 0
        else:
            shift += 5
    if shift:
        raise MalformedFeed("UDOT supplied a truncated polyline")


def _linework(value: object) -> tuple[Geometry, Coordinate | None]:
    """Decode one polyline or an array of paths within a shared vertex budget."""
    if value is None or value == "":
        return (), None
    lines = []
    anchor = None
    count = 0
    for encoded in value if isinstance(value, tuple) else (value,):
        if not isinstance(encoded, str):
            raise MalformedFeed("UDOT supplied an unsupported polyline shape")
        latitude = longitude = 0
        vertices = []
        for index, pair in enumerate(batched(_encoded_deltas(encoded), 2, strict=False), start=1):
            if len(pair) != 2:
                raise MalformedFeed("UDOT supplied an incomplete polyline position")
            if count + index > MAX_POINTS_PER_RECORD:
                raise MalformedFeed("UDOT supplied too much line geometry")
            latitude += pair[0]
            longitude += pair[1]
            if not -90 * COORDINATE_SCALE <= latitude <= 90 * COORDINATE_SCALE or not (
                -180 * COORDINATE_SCALE <= longitude <= 180 * COORDINATE_SCALE
            ):
                raise MalformedFeed("UDOT supplied invalid polyline coordinates")
            vertices.append((longitude / COORDINATE_SCALE, latitude / COORDINATE_SCALE))
        count += len(vertices)
        if vertices and anchor is None:
            anchor = vertices[0]
        if len(vertices) > 1:
            lines.append(tuple(vertices))
    return tuple(lines), anchor


def _normalize_views(value: object) -> tuple[Mapping[str, Any], ...]:
    """Read camera arrays and the provider's documented View wrapper shape."""
    if isinstance(value, Mapping):
        value = value.get("view", value)
        if isinstance(value, Mapping):
            value = (value,)
    if value is None:
        return ()
    if not isinstance(value, tuple):
        raise MalformedFeed("UDOT supplied an invalid list of camera views")
    views = []
    seen: set[str] = set()
    for view in value:
        identifier = _provider_id(view.get("id")) if isinstance(view, Mapping) else None
        if identifier is None and isinstance(view, Mapping):
            status = view.get("status")
            if isinstance(status, str) and status.strip().casefold() == "disabled":
                # A disabled placeholder without an identity cannot represent an entity.
                continue
        if identifier is None or identifier in seen:
            raise MalformedFeed("UDOT supplied a camera view without a distinct ID")
        seen.add(identifier)
        views.append(MappingProxyType({**view, "id": identifier}))
    return tuple(views)


def _read_quantity(value: object, quantity: _Quantity, *, has_default_unit: bool) -> float | None:
    """Convert known numeric or explicitly labeled values to the public unit."""
    if has_default_unit and (reading := read_number(value)) is not None:
        return reading
    if not isinstance(value, str) or len(value) > 128:
        return None
    value = value.strip()
    if has_default_unit and "," in value and _GROUPED_READING.fullmatch(value):
        return read_number(value.replace(",", ""))
    if (match := _UNIT_READING.fullmatch(value)) is None:
        return None
    magnitude, suffix = match.groups()
    if "," in magnitude:
        if _GROUPED_READING.fullmatch(magnitude) is None:
            return None
        magnitude = magnitude.replace(",", "")
    unit = quantity.source_units.get(suffix.casefold().replace(" ", ""))
    reading = read_number(magnitude)
    if reading is None or unit is None:
        return None
    if quantity.converter is None or unit == quantity.unit:
        return reading
    return read_number(quantity.converter.convert(reading, unit, quantity.unit))


def read_restriction(field: str, value: object) -> tuple[float, str] | None:
    """Decode positive posted event limits. UDOT does not specify a default length unit."""
    if (quantity := _EVENT_RESTRICTIONS.get(field)) is None:
        return None
    reading = _read_quantity(value, quantity, has_default_unit=field != "length")
    if reading is None and quantity is _RESTRICTION_LENGTH and isinstance(value, str) and len(value) <= 128:
        if (match := _FEET_AND_INCHES.fullmatch(value.strip())) and float(match[2]) < 12:
            reading = read_number(float(match[1]) + float(match[2]) / 12)
    return (reading, quantity.unit) if reading is not None and reading > 0 else None


def _is_valid_weather_reading(unit: str, reading: float) -> bool:
    """Keep impossible readings and missing-value sentinels out of numeric sensors."""
    if unit == UnitOfTemperature.FAHRENHEIT:
        return reading >= -459.67 and isfinite(
            TemperatureConverter.convert(reading, unit, UnitOfTemperature.CELSIUS)
        )
    if unit == PERCENTAGE:
        return 0 <= reading <= 100
    if unit == UnitOfSpeed.MILES_PER_HOUR:
        return reading >= 0 and isfinite(
            SpeedConverter.convert(reading, unit, UnitOfSpeed.KILOMETERS_PER_HOUR)
        )
    # Utah pass elevations and reported visibility cannot be negative.
    return reading >= 0


def _normalize_readings(fields: dict[str, Any], source: str) -> tuple[dict[str, str], int]:
    """Decode quantities with documented units and present rotating sign text."""
    units: dict[str, str] = {}
    conflicts = 0
    if quantities := _WEATHER_QUANTITIES.get(source):
        for name, quantity in quantities.items():
            # Preserve the legacy pass sensor keys, preferring the current API
            # spelling only when it supplies a valid measurement (including 0).
            if source == "mountainpasses" and name in ("wind_speed", "wind_gust"):
                key = "wind_speed_avg" if name == "wind_speed" else "wind_speed_gust"
                candidate = _read_quantity(fields.get(key), quantity, has_default_unit=True)
                if candidate is not None and _is_valid_weather_reading(quantity.unit, candidate):
                    original = _read_quantity(fields.get(name), quantity, has_default_unit=True)
                    if original is not None and _is_valid_weather_reading(quantity.unit, original):
                        conflicts += int(original != candidate)
                    fields[name] = candidate
                    del fields[key]
            reading = _read_quantity(fields.get(name), quantity, has_default_unit=True)
            if reading is None or not _is_valid_weather_reading(quantity.unit, reading):
                continue
            fields[name], units[name] = reading, quantity.unit
    elif source == "restareas":
        for name in ("car_stalls", "truck_stalls"):
            if name in fields:
                count = read_number(fields[name])
                fields[name] = int(count) if count is not None and count >= 0 and count.is_integer() else None
    elif source == "messagesigns" and (messages := fields.get("messages")) is not None:
        if isinstance(messages, str):
            messages = (messages,)
        if not isinstance(messages, tuple) or any(not isinstance(message, str) for message in messages):
            raise MalformedFeed("UDOT supplied an invalid list of sign messages")
        fields["message_text"] = tuple(
            unescape(_SIGN_TAG.sub("", _SIGN_BREAK.sub("\n", message))).strip() for message in messages
        )
    return units, conflicts


def _read_record(source: str, raw: dict[str, Any]) -> TrafficRecord:
    """Read the identity and geographic extent, then retain source details."""
    fields = dict(_field_value(raw, "", 0))
    identifier = _record_id(fields)
    if identifier is None:
        raise MalformedFeed("UDOT supplied a record without stable identity")

    place = _coordinates(fields.get("longitude"), fields.get("latitude"))
    lines, anchor = _linework(fields.get("encoded_polyline"))
    if source == "events":
        other = _coordinates(fields.get("longitude_secondary"), fields.get("latitude_secondary"))
        if not lines and place is not None and other is not None and place != other:
            lines = ((place, other),)
        # Only validated polylines may populate the geometry used by the GeoJSON export.
        fields.pop("detour_geometry", None)
        detour, _ = _linework(fields.get("detour_polyline"))
        if detour:
            fields["detour_geometry"] = detour
    if source == "cameras" and "views" in fields:
        fields["views"] = _normalize_views(fields["views"])
    if (
        source == "forecast"
        and (periods := fields.get("forecast_info")) is not None
        and (not isinstance(periods, tuple) or any(not isinstance(period, Mapping) for period in periods))
    ):
        raise MalformedFeed("UDOT supplied an invalid list of forecast periods")

    measurement_units, conflicts = _normalize_readings(fields, source)
    if place is None and not lines and source != "snowplows":
        place = anchor
    longitude, latitude = place or (None, None)
    label = _label(fields, *_LABEL_FIELDS[source])
    title = label or f"{FEEDS[source].name} {identifier}"
    if source in ("roadconditions", "forecast") and label is not None:
        title = f"{label} ({identifier})"
    return TrafficRecord(
        source,
        identifier,
        title,
        latitude,
        longitude,
        _label(fields, "roadway_name", "roadway"),
        _label(fields, "direction_of_travel", "direction", "bearing"),
        lines,
        MappingProxyType(fields),
        measurement_units,
        conflicts,
    )


def normalize_feed(source: str, payload: object) -> ParsedFeed:
    """Salvage sound rows without hiding incomplete data or duplicate IDs."""
    if source not in FEEDS:
        raise ValueError("Unknown UDOT feed")
    if not isinstance(payload, list):
        raise MalformedFeed("UDOT supplied an invalid feed array")
    if len(payload) > MAX_RECORDS:
        raise MalformedFeed(
            "UDOT supplied too many feed rows", row_count=len(payload), rejected_rows=len(payload)
        )
    records: dict[str, TrafficRecord] = {}
    rejected_ids: set[str] = set()
    rejected_rows = 0
    points = views = windows = 0
    for raw in payload:
        try:
            if not isinstance(raw, dict):
                raise MalformedFeed("UDOT supplied an invalid feed row")
            record = _read_record(source, raw)
        except MalformedFeed:
            identity = _raw_record_id(raw) if isinstance(raw, dict) else None
        else:
            points += sum(len(line) for line in record.geometry)
            if source == "events":
                points += sum(len(line) for line in record.attributes.get("detour_geometry", ()))
                if isinstance(intervals := record.attributes.get("traffic_restrictions"), tuple):
                    windows += len(intervals)
            elif source == "cameras":
                views += len(record.attributes.get("views", ()))
            if points > MAX_FEED_POINTS or views > MAX_FEED_VIEWS or windows > MAX_FEED_WINDOWS:
                raise MalformedFeed("UDOT supplied too much expanded feed data", row_count=len(payload))
            identity = record.identifier
            if identity not in records and identity not in rejected_ids:
                records[identity] = record
                continue

        rejected_rows += 1
        if identity is not None:
            rejected_ids.add(identity)
            # Neither version of a duplicate is authoritative, even when one parsed correctly.
            if records.pop(identity, None) is not None:
                rejected_rows += 1

    row_count = len(payload)
    if rejected_rows > min(MAX_REJECTED_ROWS, row_count // ACCEPTED_ROWS_PER_REJECTION):
        raise MalformedFeed(
            "UDOT supplied too many malformed feed rows", row_count=row_count, rejected_rows=rejected_rows
        )
    return ParsedFeed(tuple(records.values()), row_count, rejected_rows)


def normalize_records(source: str, payload: object) -> tuple[TrafficRecord, ...]:
    """Return normalized records for callers that do not publish feed health."""
    return normalize_feed(source, payload).records
