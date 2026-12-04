# Copyright 2026 - Foobucket

"""Compile geographic scopes and match statewide reports against them."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import pairwise
from math import atan2, cos, hypot, inf, isfinite, radians, sin
from typing import Any

from .records import TrafficRecord

type Point = tuple[float, float]
type Line = tuple[Point, ...]
type Lines = tuple[Line, ...]
type Box = tuple[float, float, float, float]

EARTH_RADIUS_KM = 6371.0088
MAX_CORRIDOR_POINTS = 1000
MAX_CORRIDOR_LINES = 50
MAX_CORRIDOR_TEXT = 200_000
MAX_ROADS_TEXT = 2000
INDEX_LEAF_SIZE = 8

_ROUTE = re.compile(
    r"(?<!\w)(interstate|i|us(?:\s+(?:route|highway|hwy))?|"
    r"state\s+(?:route|road|highway|hwy)|sr|ut(?:ah)?)[\s-]*(\d{1,4}[a-z]?)(?!\w)"
)
_DIRECTION = {
    key: f"{cardinal}bound"
    for cardinal in ("north", "south", "east", "west")
    for key in (cardinal, f"{cardinal}bound", cardinal[0], f"{cardinal[0]}b")
}
_BOTH_DIRECTIONS = frozenset({"", "any", "anydirection", "all", "alldirections", "both", "bothdirections"})


def _bounded(value: object, name: str, minimum: float, maximum: float) -> float:
    """Read a finite numeric selector value without interpreting booleans."""
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        raise ValueError(f"{name} must be a number")  # noqa: TRY004 - Config flow handles ValueError.
    try:
        number = float(value)
    except ValueError, OverflowError:
        raise ValueError(f"{name} must be a number") from None
    if not isfinite(number) or not minimum <= number <= maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return number


def _line_sources(document: object) -> Sequence[Any]:
    """Unwrap bounded WGS84 line geometries from their GeoJSON containers."""
    if not isinstance(document, Mapping) or "crs" in document:
        raise ValueError("corridor must use standard WGS84 GeoJSON")
    kind = document.get("type")
    if kind == "Feature":
        document = document.get("geometry")
        if not isinstance(document, Mapping) or "crs" in document:
            raise ValueError("corridor feature must contain WGS84 line geometry")
        kind = document.get("type")
    if kind == "LineString":
        return (document.get("coordinates"),)
    if kind == "MultiLineString":
        lines = document.get("coordinates")
        if isinstance(lines, list | tuple) and 0 < len(lines) <= MAX_CORRIDOR_LINES:
            return lines
    raise ValueError("corridor must contain LineString or MultiLineString geometries")


def _parse_route(value: object) -> Lines:
    """Decode a limited-size GeoJSON route and discard optional altitude."""
    if isinstance(value, str):
        if len(value) > MAX_CORRIDOR_TEXT:
            raise ValueError("corridor GeoJSON is too long")
        try:
            value = json.loads(value)
        except ValueError, RecursionError:
            raise ValueError("corridor must be valid GeoJSON") from None

    if isinstance(value, Mapping) and value.get("type") == "FeatureCollection":
        features = value.get("features")
        if (
            "crs" in value
            or not isinstance(features, list | tuple)
            or not 0 < len(features) <= MAX_CORRIDOR_LINES
        ):
            raise ValueError("corridor feature collection is invalid or excessive")
        if any(not isinstance(feature, Mapping) or feature.get("type") != "Feature" for feature in features):
            raise ValueError("corridor feature collection must contain Features")
        lines = [line for feature in features for line in _line_sources(feature)]
    else:
        lines = _line_sources(value)
    if len(lines) > MAX_CORRIDOR_LINES:
        raise ValueError("corridor has too many lines")

    total = 0
    parsed = []
    for line in lines:
        if not isinstance(line, list | tuple) or len(line) < 2:
            raise ValueError("corridor lines need at least two positions")
        total += len(line)
        if total > MAX_CORRIDOR_POINTS:
            raise ValueError("corridor has too many positions")
        points = []
        for position in line:
            if not isinstance(position, list | tuple) or len(position) not in (2, 3):
                raise ValueError("corridor positions need longitude and latitude")
            if any(isinstance(item, bool) or not isinstance(item, int | float) for item in position):
                raise ValueError("corridor coordinates must be numeric")
            if len(position) == 3:
                _bounded(position[2], "altitude", -inf, inf)
            points.append(
                (_bounded(position[0], "longitude", -180, 180), _bounded(position[1], "latitude", -90, 90))
            )
        parsed.append(tuple(points))
    return tuple(parsed)


@lru_cache(maxsize=4096)
def _road_keys(label: str) -> frozenset[str]:
    """Find normalized route IDs within agency labels and plain road names."""
    text = label.casefold().replace(".", "")
    words = " ".join(re.findall(r"[^\W_]+", text))
    keys = {words} if words else set()
    for designation, digits in _ROUTE.findall(text):
        if designation.startswith("i"):
            system = "i"
        elif designation.startswith("us"):
            system = "us"
        else:
            system = "sr"
        keys.add(f"{system}-{digits.lstrip('0') or '0'}")
    return frozenset(keys)


def _direction_key(label: str) -> str:
    """Ignore punctuation and spaces in compass direction labels."""
    return re.sub(r"[\s./_-]", "", label.casefold())


@dataclass(frozen=True, slots=True)
class _LocalMap:
    """Azimuthal coordinates whose distances from the center follow a sphere."""

    longitude: float
    north: float
    equator: float

    @classmethod
    def centered(cls, center: Point) -> _LocalMap:
        """Precompute the center's trigonometric values once per scope."""
        lon, lat = map(radians, center)
        return cls(lon, sin(lat), cos(lat))

    def project(self, point: Point) -> Point:
        """Convert a provider longitude and latitude to kilometer coordinates."""
        lon, lat = map(radians, point)
        latitude_sine, latitude_cosine = sin(lat), cos(lat)
        arc_sine, arc_cosine = sin(lon - self.longitude), cos(lon - self.longitude)
        x = latitude_cosine * arc_sine
        y = self.equator * latitude_sine - self.north * latitude_cosine * arc_cosine
        cross = hypot(x, y)
        dot = self.north * latitude_sine + self.equator * latitude_cosine * arc_cosine
        if cross == 0:
            return (EARTH_RADIUS_KM * atan2(0, dot), 0)
        scale = EARTH_RADIUS_KM * atan2(cross, dot) / cross
        return x * scale, y * scale


def _intersects(box: Box, other: Box) -> bool:
    """Test overlap of two boxes in local kilometer coordinates."""
    return box[0] <= other[2] and other[0] <= box[2] and box[1] <= other[3] and other[1] <= box[3]


@dataclass(frozen=True, slots=True)
class _Segment:
    """Projected segment with precomputed extent and squared length."""

    start: Point
    end: Point
    box: Box
    dx: float
    dy: float
    length_squared: float

    @classmethod
    def between(cls, start: Point, end: Point) -> _Segment:
        """Construct a line segment or a zero-length point surrogate."""
        dx, dy = end[0] - start[0], end[1] - start[1]
        box = (
            min(start[0], end[0]),
            min(start[1], end[1]),
            max(start[0], end[0]),
            max(start[1], end[1]),
        )
        return cls(start, end, box, dx, dy, dx * dx + dy * dy)

    def distance_squared(self, point: Point) -> float:
        """Measure distance to the closest point on this finite segment."""
        x, y = point[0] - self.start[0], point[1] - self.start[1]
        if not self.length_squared:
            return x * x + y * y
        at = max(0.0, min(1.0, (x * self.dx + y * self.dy) / self.length_squared))
        return (x - at * self.dx) ** 2 + (y - at * self.dy) ** 2

    def orientation(self, point: Point) -> float:
        """Return the signed side of a point in the segment's local plane."""
        return self.dx * (point[1] - self.start[1]) - self.dy * (point[0] - self.start[0])

    def is_close_to(self, other: _Segment, buffer_squared: float) -> bool:
        """Check crossing followed by the closest noncrossing endpoints."""
        if (
            _intersects(self.box, other.box)
            and self.orientation(other.start) * self.orientation(other.end) <= 0
            and other.orientation(self.start) * other.orientation(self.end) <= 0
        ):
            return True
        return (
            min(
                self.distance_squared(other.start),
                self.distance_squared(other.end),
                other.distance_squared(self.start),
                other.distance_squared(self.end),
            )
            <= buffer_squared
        )


def _segments(lines: Lines, local: _LocalMap) -> tuple[_Segment, ...]:
    """Project each distinct vertex once within its own line."""
    output = []
    for line in lines:
        points = tuple(map(local.project, line))
        pairs = pairwise(points) if len(points) > 1 else ((points[0], points[0]),)
        output.extend(_Segment.between(start, end) for start, end in pairs)
    return tuple(output)


@dataclass(frozen=True, slots=True)
class _Index:
    """A bounding-box tree that eliminates unrelated route segments."""

    extent: Box
    segments: tuple[_Segment, ...] = ()
    children: tuple[_Index, ...] = ()

    @classmethod
    def build(cls, segments: tuple[_Segment, ...]) -> _Index:
        """Recursively divide a route along its widest projected axis."""
        extent = (
            min(part.box[0] for part in segments),
            min(part.box[1] for part in segments),
            max(part.box[2] for part in segments),
            max(part.box[3] for part in segments),
        )
        if len(segments) <= INDEX_LEAF_SIZE:
            return cls(extent, segments)
        axis = 0 if extent[2] - extent[0] >= extent[3] - extent[1] else 1
        pieces = tuple(sorted(segments, key=lambda part: part.box[axis] + part.box[axis + 2]))
        middle = len(pieces) // 2
        return cls(extent, children=(cls.build(pieces[:middle]), cls.build(pieces[middle:])))

    def contains_nearby(self, segment: _Segment, target: Box, buffer_squared: float) -> bool:
        """Search only branches and segments intersecting the buffered report box."""
        if not _intersects(self.extent, target):
            return False
        if self.children:
            return any(child.contains_nearby(segment, target, buffer_squared) for child in self.children)
        return any(
            _intersects(part.box, target) and segment.is_close_to(part, buffer_squared)
            for part in self.segments
        )


def _selection_lines(record: TrafficRecord) -> Lines:
    """Use full road linework and the actual reported fix for moving plows."""
    if record.geometry and record.source != "snowplows":
        return record.geometry
    if record.longitude is None or record.latitude is None:
        return ()
    return (((record.longitude, record.latitude),),)


@dataclass(frozen=True, slots=True)
class Scope:
    """Validated filter options and precompiled geometry for repeated refreshes."""

    mode: str
    latitude: float | None
    longitude: float | None
    radius_km: float
    corridor: Lines
    buffer_km: float
    roads: frozenset[str]
    direction: str | None
    is_unlocated_included: bool
    record_limit: int
    _map: _LocalMap | None = field(init=False, repr=False, compare=False)
    _route: _Index | None = field(init=False, repr=False, compare=False)
    _reference: Point = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        """Prepare spatial selection once for the lifetime of a config scope."""
        center = (
            (self.longitude, self.latitude)
            if self.longitude is not None and self.latitude is not None
            else None
        )
        anchor = self.corridor[0][0] if self.corridor else center
        local = _LocalMap.centered(anchor) if anchor is not None else None
        route = _Index.build(_segments(self.corridor, local)) if self.corridor and local else None
        reference = local.project(center) if local and center is not None else (0.0, 0.0)
        object.__setattr__(self, "_map", local)
        object.__setattr__(self, "_route", route)
        object.__setattr__(self, "_reference", reference)

    @classmethod
    def create(cls, settings: Mapping[str, Any]) -> Scope:
        """Validate the configuration form and compile the resulting scope."""
        mode = settings.get("mode", "radius")
        if mode not in ("radius", "corridor", "statewide"):
            raise ValueError("choose radius, corridor or statewide")
        latitude, longitude = settings.get("latitude"), settings.get("longitude")
        if mode == "radius" or latitude is not None or longitude is not None:
            latitude = _bounded(latitude, "latitude", -90, 90)
            longitude = _bounded(longitude, "longitude", -180, 180)
        radius = _bounded(settings.get("radius_km", 50), "radius", 0.1, 1000)
        buffer = _bounded(settings.get("buffer_km", 2), "buffer", 0.1, 100)
        corridor = _parse_route(settings.get("corridor")) if mode == "corridor" else ()
        roads_text = settings.get("roads", "")
        if not isinstance(roads_text, str) or len(roads_text) > MAX_ROADS_TEXT:
            raise ValueError("roads must be a brief comma-separated list")
        roads = frozenset(key for label in roads_text.split(",") for key in _road_keys(label))
        direction_text = settings.get("direction")
        if direction_text is not None and not isinstance(direction_text, str):
            raise ValueError("direction must be a compass label or blank")
        direction_key = _direction_key(direction_text or "")
        direction = _DIRECTION.get(direction_key)
        if direction is None and direction_key not in _BOTH_DIRECTIONS:
            raise ValueError("choose northbound, southbound, eastbound, westbound or all directions")
        is_unlocated_included = settings.get("is_unlocated_included", True)
        if not isinstance(is_unlocated_included, bool):
            raise ValueError("unlocated selection must be true or false")  # noqa: TRY004 - Config flow contract.
        limit = _bounded(settings.get("record_limit", 25), "record limit", 1, 200)
        if not limit.is_integer():
            raise ValueError("record limit must be an integer")
        return cls(
            mode,
            latitude,
            longitude,
            radius,
            corridor,
            buffer,
            roads,
            direction,
            is_unlocated_included,
            int(limit),
        )

    def _matches_metadata(self, record: TrafficRecord) -> bool:
        """Apply the chosen road and direction only where UDOT specifies them."""
        if (
            self.roads
            and record.roadway
            and (road_keys := _road_keys(record.roadway))
            and self.roads.isdisjoint(road_keys)
        ):
            return False
        if self.direction and record.direction and record.source != "snowplows":
            direction = _DIRECTION.get(_direction_key(record.direction))
            if direction is not None and direction != self.direction:
                return False
        return True

    def _route_matches(self, segments: tuple[_Segment, ...]) -> bool:
        """Find an indexed route crossing or a segment within the buffer."""
        if self._route is None:
            return True
        padding = self.buffer_km
        for segment in segments:
            left, bottom, right, top = segment.box
            bounds = (left - padding, bottom - padding, right + padding, top + padding)
            if self._route.contains_nearby(segment, bounds, padding * padding):
                return True
        return False

    def select(self, records: Sequence[TrafficRecord]) -> tuple[TrafficRecord, ...]:
        """Return the full matching set, ordered by distance and stable identity."""
        ranked: list[tuple[float, TrafficRecord]] = []
        limit_squared = self.radius_km**2 if self.mode == "radius" else inf
        for record in records:
            if not self._matches_metadata(record):
                continue
            lines = _selection_lines(record)
            if not lines:
                if self.is_unlocated_included:
                    ranked.append((inf, record))
                continue
            if self._map is None:
                ranked.append((0.0, record))
                continue
            segments = _segments(lines, self._map)
            if not self._route_matches(segments):
                continue
            distance = min(part.distance_squared(self._reference) for part in segments)
            if distance <= limit_squared:
                ranked.append((distance, record))
        ranked.sort(key=lambda item: (item[0], item[1].source, item[1].identifier))
        return tuple(record for _, record in ranked)
