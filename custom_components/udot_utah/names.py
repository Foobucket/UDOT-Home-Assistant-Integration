# Copyright 2026 - Foobucket

"""Build short, recognizable place labels without changing UDOT report identities."""

from __future__ import annotations

import re
from collections import Counter
from hashlib import blake2s
from types import MappingProxyType
from typing import TYPE_CHECKING

from .reports import get_public_value

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from .records import TrafficRecord

type LabelKey = tuple[str, str | None]

# Home Assistant prepends the device name. Reserve space for the translated
# measurement or role even when a provider sends a whole advisory as the name.
_LABEL_LIMIT = 80
_FALLBACKS = {
    "alerts": "Alert",
    "cameras": "Camera",
    "events": "Event",
    "forecast": "Forecast",
    "messagesigns": "Sign",
    "mountainpasses": "Pass",
    "restareas": "Rest area",
    "roadconditions": "Road segment",
    "snowplows": "Plow",
    "weatherstations": "Station",
}
_DIRECTIONS = {
    key: f"{cardinal[0].upper()}B"
    for cardinal in ("north", "south", "east", "west")
    for key in (cardinal, f"{cardinal}bound", cardinal[0], f"{cardinal[0]}b")
}
# Remove markup from names only. Preserve the original report and sign formatting.
_TAG = re.compile(r"</?[a-zA-Z][^<>]*>")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_WORDS = re.compile(r"\w+")


def _text(value: object) -> str:
    """Keep names on one line, with credentials removed before shortening."""
    if not isinstance(value, str):
        return ""
    plain = _CONTROL.sub(" ", _TAG.sub(" ", get_public_value(value)))
    return " ".join(plain.split())


def _shorten(text: str, limit: int = _LABEL_LIMIT) -> str:
    """Make truncation visible and avoid splitting a word where practical."""
    if len(text) <= limit:
        return text
    head = text[: limit - 1]
    space = head.rfind(" ")
    return (head[:space] if space >= limit // 2 else head).rstrip() + "…"


def _short_id(identifier: str) -> str:
    """Keep ordinary IDs intact and distinguish long IDs with a shared prefix."""
    text = _text(identifier)
    if text and len(text) <= 24:
        return text
    digest = blake2s(identifier.encode(), digest_size=4).hexdigest()
    return f"{text[:15]}…{digest}" if text else digest


def _contains(text: str, phrase: str) -> bool:
    """Compare whole words so I-15 never gets swallowed by I-150."""
    words = " ".join(_WORDS.findall(text.casefold()))
    target = " ".join(_WORDS.findall(phrase.casefold()))
    return not target or f" {target} " in f" {words} "


def _combine(place: str, detail: str) -> str:
    """Avoid repeating a location already present in the more specific label."""
    if _contains(detail, place):
        return detail
    if _contains(place, detail):
        return place
    return f"{place} · {detail}"


def _route_label(record: TrafficRecord, detail: str) -> str:
    """Include travel direction only on feeds that describe traffic lanes."""
    road = _text(record.roadway)
    short = _DIRECTIONS.get(_text(record.direction).casefold())
    if short:
        # A direction can already be in the sign name or the road itself.
        words = _WORDS.findall(f"{road} {detail}".casefold())
        if not any(
            _DIRECTIONS.get(word) == short for word in words if word.endswith("bound") or len(word) == 2
        ):
            if road and detail.casefold().startswith(road.casefold()) and _contains(detail, road):
                return f"{road} {short}{detail[len(road) :]}"
            road = f"{road} {short}".strip()
    return _combine(road, detail)


def record_label(record: TrafficRecord) -> str:
    """Describe the site or event independently of its current reading."""
    fields = record.attributes
    source = record.source
    identifier = _short_id(record.identifier)
    fallback = f"{_FALLBACKS[source]} {identifier}"
    if source in {"roadconditions", "forecast"}:
        # A single highway can have many separately reported segments.
        road = _text(record.roadway)
        return f"{_shorten(road)} · Segment {identifier}" if road else fallback
    if source in {"events", "messagesigns"}:
        detail = _text(fields.get("location")) or _text(fields.get("name"))
        if source == "events" and not detail:
            detail = _text(fields.get("description")) or _text(fields.get("event_sub_type"))
        label = _route_label(record, detail or fallback)
    elif source == "alerts":
        label = _text(fields.get("message"))
    elif source == "cameras":
        label = _text(fields.get("location")) or _text(record.roadway)
    elif source == "weatherstations":
        label = _text(fields.get("station_name"))
    elif source == "restareas":
        label = _text(fields.get("name")) or _text(fields.get("location"))
    elif source == "mountainpasses":
        label = _combine(_text(record.roadway), _text(fields.get("name")))
    else:
        # UDOT sometimes publishes a vehicle identification number as the
        # snowplow's name. The short fleet ID is easier to find in a list.
        label = _text(fields.get("name"))
        if not label or re.fullmatch(r"[A-HJ-NPR-Z0-9]{17}", label, re.IGNORECASE):
            return fallback
    return _shorten(label or fallback)


def _camera_label(site: str, view_id: str, description: object) -> str:
    """Keep the view visible even when a camera has a long location name."""
    view = _text(description)
    if not view or _contains(site, view):
        view = f"View {_short_id(view_id)}"
    return _combine(site, _shorten(view, 48))


def selected_labels(records: Sequence[TrafficRecord]) -> Mapping[LabelKey, str]:
    """Format each selected site once, sharing it across all its measurements.

    Two cameras can point at one intersection, and two events can have the
    same description. Add a provider ID only when the short labels collide.
    """
    labels: dict[LabelKey, str] = {}
    for record in records:
        site = record_label(record)
        labels[record.identifier, None] = site
        if record.source == "cameras":
            for view in record.attributes.get("views", ()):
                view_id = view["id"]
                labels[record.identifier, view_id] = _camera_label(site, view_id, view.get("description"))

    counts = Counter((view is None, label.casefold()) for (_, view), label in labels.items())
    for (identifier, view), label in labels.items():
        if counts[view is None, label.casefold()] > 1:
            # View IDs are unique within a camera, not across the feed.
            suffix = _short_id(identifier)
            if view is not None:
                suffix += f"/{_short_id(view)}"
            labels[identifier, view] = f"{label} (#{suffix})"
    return MappingProxyType(labels)
