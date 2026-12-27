# Copyright 2026 - Foobucket
"""Validate a complete scope before an editor, import or options flow can save it."""

import json
import re
from collections.abc import Mapping
from typing import Any

from .definitions import FEEDS
from .scope import MAX_CORRIDOR_TEXT, Scope
from .units import UNIT_CHOICES

# An export without locations must be safe to share even if the author has
# entered a street address as a road name or used a private alias for a trip.
PORTABLE = frozenset(
    {
        "sources",
        "record_limit",
        "unit_system",
        "trip_summaries",
        "route_order",
        "freshness_minutes",
        "is_unlocated_included",
    }
)
PRIVATE = PORTABLE | {
    "duration_minutes",
    "roads",
    "direction",
    "mode",
    "latitude",
    "longitude",
    "radius_mi",
    "radius_km",
    "buffer_mi",
    "buffer_km",
    "corridor",
    "feed_options",
}
EXTRAS = {
    "duration_minutes",
    "trip_summaries",
    "route_order",
    "freshness_minutes",
    "feed_options",
    "zone",
    "enhanced_ui",
}
ALLOWED = PRIVATE | {"zone", "enhanced_ui"}
PRESETS = {
    "nearby": ("events", "alerts", "roadconditions", "cameras"),
    "road": ("events", "roadconditions", "cameras", "messagesigns"),
    "commute": ("events", "alerts", "roadconditions", "messagesigns", "cameras"),
    "canyon": (
        "events",
        "alerts",
        "roadconditions",
        "forecast",
        "weatherstations",
        "mountainpasses",
        "snowplows",
    ),
    "statewide": ("events", "alerts"),
}


def _geometry(values: dict[str, Any], scope: Scope) -> None:
    """Serialize geometry without user-supplied Feature properties or obsolete fields."""
    mode = values.get("mode")
    for key in ("radius", "buffer"):
        if key + "_mi" in values and key + "_km" in values:
            raise ValueError("Use one distance unit")
    if mode != "corridor":
        for key in ("buffer_mi", "buffer_km", "corridor"):
            values.pop(key, None)
    else:
        if any(all(point == path[0] for point in path) for path in scope.corridor):
            raise ValueError("Each route leg needs two distinct positions")
        line = json.dumps({"type": "MultiLineString", "coordinates": scope.corridor}, separators=(",", ":"))
        if len(line) > MAX_CORRIDOR_TEXT:
            raise ValueError("Normalized corridor too large")
        values["corridor"] = line
        for key in ("latitude", "longitude"):
            values.pop(key, None)
    if mode != "radius":
        for key in ("radius_mi", "radius_km"):
            values.pop(key, None)


def validate_options(raw: Mapping[str, Any]) -> dict[str, Any]:
    """One allowlist for all writes. Reject lossy conversions of unknown settings."""
    if set(raw) - ALLOWED or len(json.dumps(dict(raw), allow_nan=False)) > 500_000:
        raise ValueError("Unsupported or oversized scope")
    options = dict(raw)
    duration = options.get("duration_minutes", 0)
    if type(duration) is not int or not 0 <= duration <= 720:
        raise ValueError("Expected a drive duration of 0 to 720 minutes")
    sources = options.get("sources")
    if (
        not isinstance(sources, (list, tuple))
        or not sources
        or len(sources) > len(FEEDS)
        or any(not isinstance(s, str) or s not in FEEDS for s in sources)
    ):
        raise ValueError("Select valid feeds")
    options["sources"] = list(dict.fromkeys(sources))
    if options.get("unit_system", "imperial") not in UNIT_CHOICES:
        raise ValueError("Unknown unit system")
    for switch in ("trip_summaries", "enhanced_ui"):
        if not isinstance(options.get(switch, False), bool):
            raise ValueError("Invalid display preference")
    if "zone" in options and (
        options.get("mode") != "radius"
        or not isinstance(options["zone"], str)
        or not re.fullmatch(r"zone\.[a-z0-9_]{1,240}", options["zone"])
    ):
        raise ValueError("Select a zone for radius mode")
    ages = options.get("freshness_minutes", {})
    if (
        not isinstance(ages, Mapping)
        or set(ages) - {"weatherstations", "mountainpasses", "snowplows"}
        or any(type(n) is not int or not 1 <= n <= 1440 for n in ages.values())
    ):
        raise ValueError("Invalid observation age")
    options.setdefault("mode", "radius")
    if isinstance(extra := options.get("feed_options"), Mapping):
        if set(extra) - FEEDS.keys():
            raise ValueError("Unknown feed override")
        options["feed_options"] = {k: v for k, v in extra.items() if k in options["sources"]}
    scope = Scope.create(options)
    _geometry(options, scope)
    if "feed_options" in options:
        overrides = {}
        for source, rule in scope.rules.items():
            detail = dict(options["feed_options"][source])
            if "mode" in detail:
                _geometry(detail, rule.coverage)
            overrides[source] = detail
        options["feed_options"] = overrides
    return options


def export_settings(options: Mapping[str, Any], private: bool) -> dict[str, Any]:
    """Exclude credentials, local bindings and all delivery policy from both formats."""
    selected = PRIVATE if private else PORTABLE
    return {
        "format": "udot_utah",
        "version": 1,
        "private": private,
        "options": {key: value for key, value in options.items() if key in selected},
    }


def import_settings(options: Mapping[str, Any], preset: Mapping[str, Any]) -> dict[str, Any]:
    """Produce an unsaved draft. Portable presets leave the local coverage in place."""
    if (
        set(preset) != {"format", "version", "private", "options"}
        or preset.get("format") != "udot_utah"
        or type(preset["version"]) is not int
        or preset["version"] != 1
        or type(preset["private"]) is not bool
    ):
        raise ValueError("Unknown preset")
    values = preset["options"]
    private = preset["private"]
    if not isinstance(values, dict) or set(values) - (PRIVATE if private else PORTABLE):
        raise ValueError("Unsupported preset options")
    local = {k: v for k, v in options.items() if not private or k == "enhanced_ui"}
    return validate_options({**local, **values})
