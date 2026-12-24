# Copyright 2026 - Foobucket

"""Build the public contract reference with the test dependencies installed."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from homeassistant.util.yaml import load_yaml_dict

from custom_components.udot_utah.binary_sensor import _FLAGS
from custom_components.udot_utah.calendar import _CALENDARS
from custom_components.udot_utah.changes import TRAFFIC_CHANGE
from custom_components.udot_utah.coordinator import (
    REPORT_CHANGED,
    REPORT_EVENT_LIMIT,
    REPORT_OVERFLOW,
    ScopeFeed,
)
from custom_components.udot_utah.definitions import DOMAIN, FEEDS
from custom_components.udot_utah.entities import OPTIONAL_READINGS
from custom_components.udot_utah.gateway import FeedSnapshot
from custom_components.udot_utah.records import STATION_MEASUREMENT_UNITS, normalize_records
from custom_components.udot_utah.reports import display_unit
from custom_components.udot_utah.sensor import _MEASUREMENTS, _REPORT_FIELDS, _TRIP_SENSORS
from custom_components.udot_utah.summaries import forecast

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components" / DOMAIN
OUTPUT = ROOT / "docs/reference.md"
EXAMPLE_LABELS = {
    "events": "I-15 NB",
    "alerts": "Valley alert",
    "roadconditions": "SR-190",
    "weatherstations": "Summit",
    "cameras": "Summit · West",
    "messagesigns": "I-80 EB",
    "snowplows": "Plow 8",
    "forecast": "Segment 8",
    "mountainpasses": "Canyon Pass",
    "restareas": "Valley stop",
}
EVENT_FIELDS = {
    REPORT_CHANGED: (
        "config_entry_id",
        "source",
        "record_id",
        "change",
        "title",
        "roadway",
        "direction",
        "is_full_closure",
        "high_importance",
    ),
    REPORT_OVERFLOW: ("config_entry_id", "skipped"),
    TRAFFIC_CHANGE: (
        "schema_version",
        "config_entry_id",
        "source",
        "record_id",
        "kind",
        "previous_flag",
        "current_flag",
        "phase",
        "after_gap",
        "evaluated_at",
        "updated_at",
        "skipped",
    ),
}


@dataclass(frozen=True)
class Entity:
    """Represent one distinct registry identity pattern."""

    platform: str
    key: str
    suffix: str
    value: str
    initial: str = "On"
    update: str = "Feed"
    retention: str = "Device"


def _quantity(device_class: str | None, unit: str | None) -> str:
    """Pair native units with their display alternatives."""
    if device_class == "timestamp":
        return "Timestamp"
    if not unit:
        return "Count"
    units = " / ".join(dict.fromkeys((unit, display_unit(unit, metric=True))))
    return f"{device_class or 'Measurement'} · {units}"


def catalog() -> dict[str, list[Entity]]:
    """Enumerate the entity templates in platform discovery order."""
    templates = {
        "Scope": [Entity("button", "refresh", "refresh", "Button", update="Press")],
        "Every feed": [
            Entity("binary_sensor", "feed_health", "feed_health", "Connectivity"),
            Entity("sensor", "last_fetch", "last_fetch", "Timestamp"),
            Entity(
                "geo_location",
                "location",
                "{id}:map",
                "Distance · mi / km",
                "Events only",
                "Feed, home",
                "Marker",
            ),
        ],
    }
    for source in FEEDS:
        rows = templates[source] = [Entity("sensor", f"matching_{source}", "matching", "Count")]
        if source in _FLAGS:
            key = _FLAGS[source]
            rows.append(Entity("binary_sensor", key, key, "Flag"))
        if source in _CALENDARS:
            key = _CALENDARS[source]
            rows.append(Entity("calendar", key, key, "Calendar", update="Feed, clock"))
        if source == "events":
            rows.extend(
                [
                    Entity("binary_sensor", "presence", "presence", "Flag"),
                    Entity("binary_sensor", "event_closure", "{id}:closure", "Flag", retention="Report"),
                ]
            )
        if source == "weatherstations":
            rows.append(
                Entity(
                    "binary_sensor", "pavement_freezing", "pavement_freezing", "Flag", "Trip", "Feed, clock"
                )
            )
        if source == "cameras":
            rows.append(
                Entity(
                    "camera", "snapshot", "{id}:view:{view}", "Image", update="Request", retention="Selected"
                )
            )
        for key, (feed, kind, unit) in _TRIP_SENSORS.items():
            if source == feed:
                rows.append(Entity("sensor", key, key, _quantity(kind, unit), "Trip", "Feed, clock"))
        if source in _REPORT_FIELDS:
            rows.append(Entity("sensor", f"report_{source}", "{id}:report", "Text", retention="Report"))
        for m in _MEASUREMENTS.get(source, ()):
            value = _quantity(m.device_class, STATION_MEASUREMENT_UNITS.get(m.field))
            rows.append(Entity("sensor", m.field, "{id}:" + m.field, value, retention="Selected"))
        for key in OPTIONAL_READINGS.get(source, ()):
            rows.append(Entity("sensor", key, "{id}:" + key, "Text", "Off", retention="Selected"))
    return templates


def _load(file: str) -> dict[str, Any]:
    """Read the same translation and icon metadata shipped with the integration."""
    result: dict[str, Any] = json.loads((COMPONENT / file).read_text(encoding="utf-8"))
    return result


def _selector(field: dict[str, Any]) -> str:
    """Describe editor fields, including list shape, choices and limits."""
    name, options = next(iter(field["selector"].items()))
    if name == "number":
        return f"{options['min']}–{options['max']}"
    if name == "select":
        if options.get("translation_key") == "source":
            return "Feed keys" if options.get("multiple") else "Feed key"
        return " / ".join(o["value"] for o in options["options"])
    return str(name).replace("_", " ") + (" list" if options.get("multiple") else "")


def _example() -> str:
    """Render a real response using only invented segment data."""
    rows = normalize_records(
        "forecast",
        [
            {
                "Id": "A7",
                "Roadway": "Example road",
                "ForecastInfo": [
                    {"Timeframe": "Morning", "Condition": "Yellow", "ConditionReason": "Wet"},
                    {"Condition": "Green", "ConditionReason": "Dry"},
                ],
            }
        ],
    )
    return json.dumps(forecast(ScopeFeed(FeedSnapshot(rows, True), rows, (), {}), 10), indent=2)


def render() -> str:
    """Produce deterministic GitHub Markdown with no timestamps or local paths."""
    names = _load("translations/en.json")
    spanish = _load("translations/es.json")
    icons = _load("icons.json")
    lines = [
        """<!-- Copyright 2026 - Foobucket -->

# Entity, action and event reference

[Choose an entity](entities.md) · [Action examples](actions.md) · [Automations](automations.md) · [Source fields](sources.md)

This inventory uses the installed English and Spanish labels. Names in the first column use sample locations. Home Assistant adds the device name. A scope device uses the entry ID and suffix. All feed devices use the entry ID, feed key and suffix. Treat provider IDs as opaque text.

- **On** and **Off** describe new entities. **Trip** requires **Trip summaries**. Map markers start enabled for events only.
- **Device** follows its scope or feed. **Selected** needs a matching selected record. **Report** and **Marker** can also qualify for automatic cleanup. See [entity changes](entities.md#after-an-update).
- **Feed** updates on a refresh. **Clock** also covers posted schedule boundaries and age limits. **Request** means an on-demand image. Marker distances follow changes to the home location.
- Counts and numeric measurements use the measurement state class. The table shows device classes and display units where applicable. Optional text readings retain their supplied text or include units when confirmed.
- A feed outage makes dependent totals unavailable. The health indicator shows the failure. [Read the states](user-guide.md#read-the-states) before using a negative result.

## Entities"""
    ]
    for source, entries in catalog().items():
        title = f"{FEEDS[source].name} · `{source}`" if source in FEEDS else source
        lines.extend(
            [
                "",
                f"### {title}",
                "",
                "| Example · Spanish | Platform · key | Suffix | Value | Default | Update · retention | Icon |",
                "| --- | --- | --- | --- | --- | --- | --- |",
            ]
        )
        for e in entries:
            label = EXAMPLE_LABELS.get(source, "Report")
            en = names["entity"][e.platform][e.key]["name"].format(label=label)
            es = spanish["entity"][e.platform][e.key]["name"].format(label=label)
            icon = icons["entity"].get(e.platform, {}).get(e.key, {}).get("default", "HA default")
            lines.append(
                f"| {en}<br>{es} | `{e.platform}`<br>`{e.key}` | `{e.suffix}` | {e.value} | {e.initial} | {e.update} · {e.retention} | {icon} |"
            )
    lines.extend(
        [
            "",
            "## Actions",
            "",
            "Each action uses a loaded scope and returns data. Calls with user context require an administrator. Numbers in the editor use whole steps. A dash means the field has no editor default.",
        ]
    )
    for key, service in load_yaml_dict(COMPONENT / "services.yaml").items():
        info = names["services"][key]
        lines.extend(
            [
                "",
                f"### {info['name']} · {spanish['services'][key]['name']}",
                "",
                f"`{DOMAIN}.{key}` · {info['description']}",
                "",
                "| Field | Accepts | Required | Default | Use |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for name, field in service["fields"].items():
            required = "Yes" if field.get("required") else "No"
            default = str(field.get("default", "—")).lower()
            lines.append(
                f"| `{name}` | {_selector(field)} | {required} | {default} | {info['fields'][name]['description']} |"
            )
    lines.extend(
        [
            "",
            "## Forecast response",
            "",
            "An invented segment illustrates a period without a reported timeframe.",
            "",
            "```json",
            _example(),
            "```",
            "",
            "## Event fields",
            "",
            f"Each change stream has its own limit of {REPORT_EVENT_LIMIT} individual changes per evaluation. Check the skipped count after a large update. The original report event includes only the flag for its feed. [Event meanings](actions.md#traffic-changes)",
            "",
            "| Event | Fields |",
            "| --- | --- |",
        ]
    )
    for event, keys in EVENT_FIELDS.items():
        fields = ", ".join(f"`{key}`" for key in keys)
        lines.append(f"| `{event}` | {fields} |")
    lines.extend(
        ["", "Regenerate this page with `python -m tools.reference` in the project’s test environment.", ""]
    )
    return "\n".join(lines)


if __name__ == "__main__":
    OUTPUT.write_text(render(), encoding="utf-8", newline="\n")
