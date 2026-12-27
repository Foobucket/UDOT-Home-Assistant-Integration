# Copyright 2026 - Foobucket

"""Compile geographic scopes and match statewide reports against them."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import islice, pairwise
from math import atan2, cos, hypot, inf, isfinite, radians, sin, sqrt
from typing import Any, Never

from .definitions import FEEDS
from .records import TrafficRecord, read_flag
from .reports import get_report_instant

type Point = tuple[float, float]
type Line = tuple[Point, ...]
type Lines = tuple[Line, ...]
type Box = tuple[float, float, float, float]

EARTH_RADIUS_KM = 6371.0088
KILOMETERS_PER_MILE = 1.609344
MIN_SCOPE_DISTANCE_MI = 0.05
MAX_CORRIDOR_POINTS = 5000
MAX_CORRIDOR_LINES = 50
MAX_CORRIDOR_TEXT = 200_000
MAX_ROADS_TEXT = 2000
INDEX_LEAF_SIZE = 8

_ROUTE = re.compile(
    r"(?<!\w)(interstate|i|us(?:\s+(?:route|highway|hwy))?|"
    r"state\s+(?:route|road|highway|hwy)|sr|ut(?:ah)?)[\s-]*(\d{1,4})([a-z]{0,2})(?!\w)"
    r"(?:\s+(northbound|southbound|eastbound|westbound|[nsew]b)\b)?"
)
_DIRECTION = {
    key: f"{cardinal}bound"
    for cardinal in ("north", "south", "east", "west")
    for key in (cardinal, f"{cardinal}bound", cardinal[0], f"{cardinal[0]}b")
}
_BOTH_DIRECTIONS = frozenset({"", "any", "anydirection", "all", "alldirections", "both", "bothdirections"})
_TRAVEL_DIRECTION_SOURCES = frozenset({"events", "messagesigns"})
_ROAD_WORDS = {"hwy": "highway", "pkwy": "parkway", "st": "street", "rd": "road", "blvd": "boulevard"}


class ScopeInputError(ValueError):
    """Identify the scope form field and its translated error message."""

    def __init__(self, field: str, translation_key: str, message: str) -> None:
        """Keep a field-specific setup error alongside the readable explanation."""
        super().__init__(message)
        self.field = field
        self.translation_key = translation_key


def _invalid_geojson_constant(_: str) -> Never:
    """Reject NaN and infinity anywhere in route JSON, including metadata."""
    raise ValueError("corridor must contain valid JSON values")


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


@dataclass(frozen=True, slots=True)
class ScopeDistance:
    """Handle one coverage distance in either unit without rounding the spatial filter."""

    name: str
    default_mi: float
    default_km: float
    maximum_mi: float

    def key(self, metric: bool) -> str:
        """Use a unit-bearing key so saved numbers always carry their meaning."""
        return f"{self.name}_{'km' if metric else 'mi'}"

    def bounds(self, metric: bool) -> tuple[float, float]:
        """Offer the same physical range in both systems."""
        factor = KILOMETERS_PER_MILE if metric else 1.0
        return MIN_SCOPE_DISTANCE_MI * factor, self.maximum_mi * factor

    def _stored(self, settings: Mapping[str, Any]) -> tuple[bool, float]:
        """Read the stored unit, including the original kilometer default when omitted."""
        metric = self.key(False) not in settings
        value = settings.get(self.key(metric), self.default_km)
        return metric, _bounded(value, self.name, *self.bounds(metric))

    def kilometers(self, settings: Mapping[str, Any]) -> float:
        """Return the precise distance used by the geographic filter."""
        metric, value = self._stored(settings)
        return value if metric else value * KILOMETERS_PER_MILE

    def display(self, settings: Mapping[str, Any], metric: bool) -> float:
        """Convert for display only, keeping rounded values inside the selector's range."""
        stored_metric, value = self._stored(settings)
        if stored_metric == metric:
            return value
        converted = value * KILOMETERS_PER_MILE if metric else value / KILOMETERS_PER_MILE
        low, high = self.bounds(metric)
        return max(low, min(high, round(converted, 6)))

    def setting(self, amount: object, metric: bool, previous: Mapping[str, Any] | None) -> tuple[str, float]:
        """Store edits in the submitted unit and keep the precise boundary on a unit-only change."""
        value = _bounded(amount, self.name, *self.bounds(metric))
        if previous is not None:
            try:
                if value == self.display(previous, metric):
                    stored_metric, original = self._stored(previous)
                    return self.key(stored_metric), original
            except ValueError:
                pass  # A user can replace an invalid stored distance with a valid one.
        return self.key(metric), value


SCOPE_DISTANCES = {
    "radius": ScopeDistance("radius", default_mi=30, default_km=50, maximum_mi=625),
    "corridor": ScopeDistance("buffer", default_mi=1, default_km=2, maximum_mi=65),
}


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
        if isinstance(lines, list | tuple) and len(lines) > MAX_CORRIDOR_LINES:
            raise ScopeInputError("corridor", "corridor_too_large", "corridor has too many lines")
        if isinstance(lines, list | tuple) and lines:
            return lines
    raise ValueError("corridor must contain LineString or MultiLineString geometries")


def _parse_route(value: object) -> Lines:
    """Decode a limited-size GeoJSON route and discard optional altitude."""
    if isinstance(value, str):
        if len(value) > MAX_CORRIDOR_TEXT:
            raise ScopeInputError("corridor", "corridor_too_large", "corridor GeoJSON is too long")
        try:
            value = json.loads(value, parse_constant=_invalid_geojson_constant)
        except ValueError, RecursionError:
            raise ValueError("corridor must be valid GeoJSON") from None

    lines: Sequence[Any]
    if isinstance(value, Mapping) and value.get("type") == "FeatureCollection":
        features = value.get("features")
        if "crs" in value or not isinstance(features, list | tuple) or not features:
            raise ValueError("corridor feature collection is invalid")
        if len(features) > MAX_CORRIDOR_LINES:
            raise ScopeInputError("corridor", "corridor_too_large", "corridor has too many features")
        if any(not isinstance(feature, Mapping) or feature.get("type") != "Feature" for feature in features):
            raise ValueError("corridor feature collection must contain Features")
        lines = [line for feature in features for line in _line_sources(feature)]
    else:
        lines = _line_sources(value)
    if len(lines) > MAX_CORRIDOR_LINES:
        raise ScopeInputError("corridor", "corridor_too_large", "corridor has too many lines")

    total = 0
    parsed = []
    for line in lines:
        if not isinstance(line, list | tuple) or len(line) < 2:
            raise ValueError("corridor lines need at least two positions")
        total += len(line)
        if total > MAX_CORRIDOR_POINTS:
            raise ScopeInputError("corridor", "corridor_too_large", "corridor has too many positions")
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
def _road_label(label: str) -> tuple[str, tuple[tuple[str, str | None], ...]]:
    """Find normalized route IDs within agency labels and plain road names."""
    text = label.casefold().replace(".", "")
    words = re.findall(r"[^\W_]+", text)
    routes = []
    for designation, digits, suffix, travel in _ROUTE.findall(text):
        if designation.startswith("i"):
            system = "i"
        elif designation.startswith("us"):
            system = "us"
        else:
            system = "sr"
        direction = _DIRECTION.get(travel or suffix)
        route_suffix = suffix if suffix and suffix not in _DIRECTION else ""
        routes.append((f"{system}-{int(digits)}{route_suffix}", direction))
    return " ".join(_ROAD_WORDS.get(word, word) for word in words), tuple(routes)


def _direction_key(label: str) -> str:
    """Ignore punctuation and spaces in compass direction labels."""
    return re.sub(r"[\s./_-]", "", label.casefold())


@dataclass(frozen=True, slots=True)
class _RoadFilter:
    """Match a complete highway identification or a contiguous named-road phrase."""

    phrase: str
    route: str | None = None
    direction: str | None = None

    @classmethod
    def parse(cls, value: str) -> _RoadFilter:
        """Keep an explicit direction on a numbered-road filter."""
        phrase, routes = _road_label(value)
        if len(routes) == 1 and _ROUTE.fullmatch(value.casefold().replace(".", "")):
            route, direction = routes[0]
            return cls(phrase, route, direction)
        return cls(phrase)

    def matches(self, words: str, routes: tuple[tuple[str, str | None], ...], direction: str | None) -> bool:
        """Avoid treating a partial street-name token or conflicting bearing as a match."""
        if self.route is None:
            return f" {self.phrase} " in f" {words} "
        return any(
            route == self.route and (self.direction is None or (bearing or direction) == self.direction)
            for route, bearing in routes
        )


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


def _box_distance_squared(box: Box, point: Point) -> float:
    """Give a lower bound on distance to any segment enclosed by a box."""
    x, y = point
    dx = max(0.0, box[0] - x, x - box[2])
    dy = max(0.0, box[1] - y, y - box[3])
    return dx * dx + dy * dy


@dataclass(frozen=True, slots=True)
class _Segment:
    """Projected segment with precomputed extent and squared length."""

    start: Point
    end: Point
    box: Box
    dx: float
    dy: float
    length_squared: float
    offset: float = 0.0

    @classmethod
    def between(cls, start: Point, end: Point, offset: float = 0.0) -> _Segment:
        """Construct a line segment or a zero-length point surrogate."""
        dx, dy = end[0] - start[0], end[1] - start[1]
        box = (
            min(start[0], end[0]),
            min(start[1], end[1]),
            max(start[0], end[0]),
            max(start[1], end[1]),
        )
        return cls(start, end, box, dx, dy, dx * dx + dy * dy, offset)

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

    def separation_squared(self, other: _Segment) -> float:
        """Measure separation between finite segments, including zero at a crossing."""
        if (
            _intersects(self.box, other.box)
            and self.orientation(other.start) * self.orientation(other.end) <= 0
            and other.orientation(self.start) * other.orientation(self.end) <= 0
        ):
            return 0.0
        return min(
            self.distance_squared(other.start),
            self.distance_squared(other.end),
            other.distance_squared(self.start),
            other.distance_squared(self.end),
        )


def _segments(lines: Lines, local: _LocalMap) -> tuple[_Segment, ...]:
    """Project each distinct vertex once within its own line."""
    output: list[_Segment] = []
    offset = 0.0
    for line in lines:
        points = tuple(map(local.project, line))
        pairs = pairwise(points) if len(points) > 1 else ((points[0], points[0]),)
        for start, end in pairs:
            part = _Segment.between(start, end, offset)
            output.append(part)
            offset += sqrt(part.length_squared)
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

    def chainage(self, point: Point, best: tuple[float, float]) -> tuple[float, float]:
        """Find nearest segment and along-route offset with stable ties at crossings."""
        if _box_distance_squared(self.extent, point) > best[0]:
            return best
        for part in self.segments:
            along = 0.0
            if part.length_squared:
                dot = (point[0] - part.start[0]) * part.dx + (point[1] - part.start[1]) * part.dy
                along = max(0.0, min(part.length_squared, dot)) / sqrt(part.length_squared)
            best = min(best, (part.distance_squared(point), part.offset + along))
        for child in sorted(self.children, key=lambda c: _box_distance_squared(c.extent, point)):
            best = child.chainage(point, best)
        return best

    def nearest_squared(self, segment: _Segment, target: Box) -> float:
        """Find separation to route segments within the buffered report box."""
        if not _intersects(self.extent, target):
            return inf
        best = inf
        if self.children:
            for child in self.children:
                best = min(best, child.nearest_squared(segment, target))
                if not best:
                    return 0.0
        else:
            for part in self.segments:
                if _intersects(part.box, target):
                    best = min(best, segment.separation_squared(part))
                    if not best:
                        return 0.0
        return best

    def nearest_point_squared(self, point: Point, limit: float) -> float:
        """Search near branches first so the closest segment narrows later searches."""
        if _box_distance_squared(self.extent, point) > limit:
            return inf
        if not self.children:
            return min(part.distance_squared(point) for part in self.segments)
        first, second = self.children
        if _box_distance_squared(second.extent, point) < _box_distance_squared(first.extent, point):
            first, second = second, first
        best = first.nearest_point_squared(point, limit)
        if not best:
            return 0.0
        # The box lower bound can rule out the other child once a near segment is found.
        return min(best, second.nearest_point_squared(point, min(best, limit)))


def _recency_rank(record: TrafficRecord) -> float:
    """Sort known timestamps newest first and let undated records sort last."""
    for name in ("last_updated", "reported"):
        if stamp := get_report_instant(record.attributes.get(name)):
            return -stamp.timestamp()
    return inf


def _identifier_rank(identifier: str) -> tuple[int, int, str]:
    """Give numeric IDs a stable numeric rather than lexicographic tie-breaker."""
    if len(identifier) <= 32 and identifier.isascii() and identifier.removeprefix("-").isdigit():
        return (0, int(identifier), identifier)
    return (1, 0, identifier)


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
    route_order: bool = False
    rules: Mapping[str, FeedRule] = field(default_factory=dict, hash=False)
    _map: _LocalMap | None = field(init=False, repr=False, compare=False)
    _route: _Index | None = field(init=False, repr=False, compare=False)
    _reference: Point = field(init=False, repr=False, compare=False)
    _road_filters: tuple[_RoadFilter, ...] = field(init=False, repr=False, compare=False)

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
        object.__setattr__(self, "_road_filters", tuple(_RoadFilter.parse(label) for label in self.roads))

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
        radius = SCOPE_DISTANCES["radius"].kilometers(settings)
        buffer = SCOPE_DISTANCES["corridor"].kilometers(settings)
        corridor: Lines = ()
        if mode == "corridor":
            try:
                corridor = _parse_route(settings.get("corridor"))
            except ScopeInputError:
                raise
            except ValueError as err:
                raise ScopeInputError("corridor", "invalid_corridor", str(err)) from None
        roads_text = settings.get("roads", "")
        if not isinstance(roads_text, str) or len(roads_text) > MAX_ROADS_TEXT:
            raise ScopeInputError("roads", "invalid_roads", "roads must be a brief comma-separated list")
        roads = frozenset(
            label for part in roads_text.split(",") if (label := part.strip()) and _road_label(label)[0]
        )
        direction_text = settings.get("direction")
        if direction_text is not None and not isinstance(direction_text, str):
            raise ScopeInputError(
                "direction", "invalid_direction", "direction must be a compass label or blank"
            )
        direction_key = _direction_key(direction_text or "")
        direction = _DIRECTION.get(direction_key)
        if direction is None and direction_key not in _BOTH_DIRECTIONS:
            raise ScopeInputError(
                "direction", "invalid_direction", "choose a travel direction or all directions"
            )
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
            _switch(settings, "route_order"),
            _rules(settings),
        )

    def _metadata_rejection(self, record: TrafficRecord) -> str | None:
        """Apply the chosen road and direction only where UDOT specifies them."""
        direction = None
        if record.direction and record.source in _TRAVEL_DIRECTION_SOURCES:
            direction = _DIRECTION.get(_direction_key(record.direction))
        if self.direction and direction and direction != self.direction:
            return "direction"
        if self._road_filters and record.roadway:
            phrase, routes = _road_label(record.roadway)
            if phrase and not any(road.matches(phrase, routes, direction) for road in self._road_filters):
                return "road"
        return None

    def _route_distance(self, route: _Index, segments: tuple[_Segment, ...]) -> float:
        """Find the closest buffered route segment, ignoring the route's first vertex."""
        padding = self.buffer_km
        distance = inf
        for segment in segments:
            left, bottom, right, top = segment.box
            bounds = (left - padding, bottom - padding, right + padding, top + padding)
            distance = min(distance, route.nearest_squared(segment, bounds))
            if not distance:
                break
        return distance

    def select(
        self,
        records: Sequence[TrafficRecord],
        rule: FeedRule | None = None,
        excluded: dict[str, str] | None = None,
    ) -> tuple[TrafficRecord, ...]:
        """Return the full matching set, ordered by distance and stable identity."""
        ranked: list[tuple[float, TrafficRecord]] = []
        limit = {"radius": self.radius_km**2, "corridor": self.buffer_km**2}.get(self.mode, inf)
        for record in records:
            if reason := self._metadata_rejection(record) or (rule and rule.rejection(record)):
                if excluded is not None:
                    excluded[record.identifier] = reason
                continue
            # A plow's trail is historical. Its last reported fix determines scope membership.
            lines = record.geometry if record.source != "snowplows" else ()
            point = (
                (record.longitude, record.latitude)
                if record.longitude is not None and record.latitude is not None
                else None
            )
            if not lines and point is None:
                if self.is_unlocated_included:
                    rank = _recency_rank(record) if self._map is None else inf
                    ranked.append((rank, record))
                elif excluded is not None:
                    excluded[record.identifier] = "missing_location"
                continue
            if self._map is None:
                ranked.append((_recency_rank(record), record))
                continue
            if not lines and point is not None:
                projected = self._map.project(point)
                if self._route is not None:
                    distance = self._route.nearest_point_squared(projected, limit)
                else:
                    dx = projected[0] - self._reference[0]
                    dy = projected[1] - self._reference[1]
                    distance = dx * dx + dy * dy
            else:
                segments = _segments(lines, self._map)
                distance = (
                    self._route_distance(self._route, segments)
                    if self._route is not None
                    else min(part.distance_squared(self._reference) for part in segments)
                )
            if distance <= limit:
                ranked.append((distance, record))
            elif excluded is not None:
                excluded[record.identifier] = self.mode
        ranked.sort(key=lambda item: (item[0], item[1].source, _identifier_rank(item[1].identifier)))
        return tuple(record for _, record in ranked)

    def distance_km(self, longitude: float, latitude: float) -> float | None:
        """Measure to the nearest route segment or the configured ranking center."""
        if self._map is None:
            return None
        point = self._map.project((longitude, latitude))
        if self._route is not None:
            return sqrt(self._route.nearest_point_squared(point, inf))
        return hypot(point[0] - self._reference[0], point[1] - self._reference[1])

    def _order(self, record: TrafficRecord) -> float:
        """Project an anchor onto the nearest leg, breaking loop ties by route order."""
        if not self._map or not self._route:
            return inf
        if record.longitude is not None and record.latitude is not None:
            point = (record.longitude, record.latitude)
        elif record.geometry:
            point = record.geometry[0][0]
        else:
            return inf
        x, y = self._map.project(point)
        # The index visits only branches capable of improving the current answer.
        return self._route.chainage((x, y), (inf, inf))[1]

    def project(
        self, source: str, records: Sequence[TrafficRecord], *, excluded: dict[str, str] | None = None
    ) -> tuple[tuple[TrafficRecord, ...], tuple[TrafficRecord, ...]]:
        """Apply feed filters before selection. Missing favorites keep their slots."""
        rule = self.rules.get(source)
        scope = rule.coverage if rule else self
        matches = scope.select(records, rule, excluded)
        if self.route_order and scope._route:
            matches = tuple(sorted(matches, key=scope._order))
        if not rule:
            return matches, matches[: self.record_limit]
        by_id = {r.identifier: r for r in matches}
        pinned = (by_id[x] for x in rule.pins if x in by_id)
        rest = (r for r in matches if r.identifier not in rule.pins)
        return matches, (*pinned, *islice(rest, rule.limit - len(rule.pins)))

    def match_reasons(self, record: TrafficRecord) -> list[str]:
        """Explain criteria already satisfied by a projected record, without matching it again."""
        rule = self.rules.get(record.source)
        scope = rule.coverage if rule else self
        located = (record.longitude is not None and record.latitude is not None) or (
            record.source != "snowplows" and record.geometry
        )
        reasons = [scope.mode if located else "missing_location"]
        if scope.roads:
            reasons.append("road" if record.roadway else "missing_road")
        if scope.direction and record.source in _TRAVEL_DIRECTION_SOURCES:
            known = _direction_key(record.direction or "") in _DIRECTION
            reasons.append("direction" if known else "missing_direction")
        if rule:
            reasons.append("override")
            reasons.extend(
                name
                for name, active in (
                    ("favorite", record.identifier in rule.pins),
                    ("full_closure", rule.full_only),
                    ("event_type", rule.events),
                    ("severity", rule.severities),
                    ("region", rule.regions),
                    ("mileposts", rule.miles),
                )
                if active
            )
        return reasons

    def views_for(self, identifier: str) -> tuple[str, ...]:
        """Return an explicit view selection, or an empty tuple for all views."""
        rule = self.rules.get("cameras")
        return rule.pins.get(identifier, ()) if rule else ()


def _terms(value: Any, maximum: int = 64) -> tuple[str, ...]:
    """Validate short, distinct strings without coercing opaque IDs to numbers."""
    if (
        not isinstance(value, (list, tuple))
        or len(value) > maximum
        or any(not isinstance(v, str) or not v.strip() or len(v) > 256 or not v.isprintable() for v in value)
        or len(set(value)) != len(value)
    ):
        raise ValueError("Invalid filter choices")
    return tuple(value)


def _mile(value: object) -> float | None:
    """Accept only a plain posted mile or MP number, never arbitrary embedded digits."""
    match = re.fullmatch(r"\s*(?:MP\s*)?(\d{1,5}(?:\.\d+)?)\s*", str(value), re.I)
    return float(match[1]) if match else None


@dataclass(frozen=True, slots=True)
class FeedRule:
    """Additional criteria for one feed, compiled once when the scope changes."""

    coverage: Scope
    limit: int
    pins: Mapping[str, tuple[str, ...]]
    strict: bool
    full_only: bool
    events: frozenset[str]
    severities: frozenset[str]
    regions: frozenset[str]
    miles: tuple[float, float] | None

    def rejection(self, report: TrafficRecord) -> str | None:
        """Require explicit evidence for positively selected event and region criteria."""
        fields = report.attributes
        if self.strict:
            if self.coverage.roads and not report.roadway:
                return "missing_road"
            if (
                self.coverage.direction
                and report.source in _TRAVEL_DIRECTION_SOURCES
                and _direction_key(report.direction or "") not in _DIRECTION
            ):
                return "missing_direction"
        if self.full_only and read_flag(fields.get("is_full_closure")) is not True:
            return "full_closure"
        for key, choices in (("event_type", self.events), ("severity", self.severities)):
            if choices and str(fields.get(key) or "unknown").casefold() not in choices:
                return key
        if self.regions:
            regions = fields.get("regions")
            if not isinstance(regions, tuple) or not any(str(r).casefold() in self.regions for r in regions):
                return "region"
        if self.miles is None:
            return None
        # A range without a road is ambiguous, even for otherwise permissive filters.
        a, b = (_mile(fields.get(k)) for k in ("mp_start", "mp_end"))
        points = [v for v in (a, b) if v is not None]
        if not report.roadway or not points or min(points) > self.miles[1] or max(points) < self.miles[0]:
            return "mileposts"
        return None


_GEOGRAPHY = {"mode", "latitude", "longitude", "radius_mi", "radius_km", "corridor", "buffer_mi", "buffer_km"}
_COMMON = {"roads", "direction", "is_unlocated_included"}
_EVENT = {"event_types", "severities", "full_closures_only", "mileposts"}


def _switch(values: Mapping[str, Any], key: str, default: bool = False) -> bool:
    """Boolean settings must be explicit, including in imported configuration."""
    result = values.get(key, default)
    if not isinstance(result, bool):
        raise ValueError("Expected a switch")
    return result


def _rules(options: Mapping[str, Any]) -> dict[str, FeedRule]:
    """Compile per-feed settings without letting a missing mode widen coverage."""
    overrides = options.get("feed_options", {})
    if not isinstance(overrides, Mapping) or set(overrides) - FEEDS.keys():
        raise ValueError("Invalid feed overrides")
    rules = {}
    for source, raw in overrides.items():
        keys = _GEOGRAPHY | _COMMON | {"limit", "pins", "strict"}
        if source == "events":
            keys |= _EVENT
        if source == "alerts":
            keys.add("regions")
        if not isinstance(raw, Mapping) or set(raw) - keys:
            raise ValueError("Unsupported feed setting")
        inherited = {k: v for k, v in options.items() if k in _COMMON | {"record_limit"}}
        if "mode" not in raw:
            if _GEOGRAPHY.intersection(raw):
                raise ValueError("Select a coverage type first")
            inherited.update({k: v for k, v in options.items() if k in _GEOGRAPHY})
        inherited.update(raw)
        coverage = Scope.create(inherited)
        limit = raw.get("limit", coverage.record_limit)
        entries = raw.get("pins", [])
        if (
            type(limit) is not int
            or not 1 <= limit <= 200
            or not isinstance(entries, (list, tuple))
            or len(entries) > limit
        ):
            raise ValueError("Invalid limit or too many favorites")
        pins = {}
        for pin in entries:
            if not isinstance(pin, Mapping) or set(pin) - {"id", "views"}:
                raise ValueError("Invalid favorite")
            key = _terms([pin.get("id")])[0]
            views = _terms(pin.get("views", []))
            if key in pins or (views and source != "cameras"):
                raise ValueError("Invalid favorite view")
            pins[key] = views
        miles = None
        if "mileposts" in raw:
            pair = raw["mileposts"]
            if not isinstance(pair, (list, tuple)) or len(pair) != 2 or len(coverage.roads) != 1:
                raise ValueError("Select one road and two mileposts")
            low, high = sorted(_bounded(x, "milepost", 0, 99999) for x in pair)
            miles = (low, high)
        events, severities, regions = (
            frozenset(t.casefold() for t in _terms(raw.get(k, [])))
            for k in ("event_types", "severities", "regions")
        )
        rules[source] = FeedRule(
            coverage,
            limit,
            pins,
            _switch(raw, "strict"),
            _switch(raw, "full_closures_only"),
            events,
            severities,
            regions,
            miles,
        )
    return rules
