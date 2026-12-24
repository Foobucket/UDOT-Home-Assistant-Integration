# Copyright 2026 - Foobucket
"""Keep the published inventory and sample inputs verifiable without network access."""

import json
from datetime import UTC, datetime
from unittest.mock import Mock, patch

from homeassistant.helpers.selector import selector
from homeassistant.util.yaml import load_yaml_dict
from test_report_changes import _observer, _report

from custom_components.udot_utah import changes
from custom_components.udot_utah.coordinator import REPORT_CHANGED, REPORT_EVENT_LIMIT, REPORT_OVERFLOW
from custom_components.udot_utah.definitions import FEEDS
from custom_components.udot_utah.records import normalize_records
from tools import reference


def test_reproducible_reference():
    """Every entity name must have an entry and each editor selector must validate."""
    assert reference.OUTPUT.read_text(encoding="utf-8") == reference.render()
    keys = {(e.platform, e.key) for entries in reference.catalog().values() for e in entries}
    services = load_yaml_dict(reference.COMPONENT / "services.yaml")
    for language in ("en", "es"):
        names = reference._load(f"translations/{language}.json")
        assert keys == {(platform, key) for platform, items in names["entity"].items() for key in items}
        assert names["services"].keys() == services.keys()
        for name, service in services.items():
            assert names["services"][name]["fields"].keys() == service["fields"].keys()
            for field in service["fields"].values():
                assert selector(field["selector"]) is not None
    compare = services["compare_trips"]["fields"]["config_entry_ids"]
    assert selector(compare["selector"])(["trip1", "trip2"]) == ["trip1", "trip2"]


def test_source_register():
    """Validate minimal examples as real UDOT-shaped records for all ten adapters."""
    text = (reference.ROOT / "docs/sources.md").read_text(encoding="utf-8")
    data = json.loads(text.split("```json")[1].split("```")[0])
    assert data.keys() == FEEDS.keys()
    for source, raw in data.items():
        path = FEEDS[source].path
        assert path in text and f"/help/endpoint/{path.rsplit('/', 1)[-1]}" in text
        (record,) = normalize_records(source, [raw])
        assert record.source == source and record.identifier == str(raw.get("Id", raw.get("ID")))


def test_event_reference():
    """Verify payload fields using the actual event publishers, including overflow."""
    publish = _observer()
    publish([])
    events = publish([_report(i) for i in range(REPORT_EVENT_LIMIT + 1)])
    assert set(events[0][1]) == set(reference.EVENT_FIELDS[REPORT_CHANGED]) - {"high_importance"}
    assert set(events[-1][1]) == set(reference.EVENT_FIELDS[REPORT_OVERFLOW])
    hass = Mock()
    with patch.object(changes, "async_notify"):
        changes._publish(
            hass, "trip", [changes._Change("events", "added", False, _report(1))], datetime.now(UTC)
        )
    name, data = hass.bus.async_fire.call_args.args
    assert set(data) == set(reference.EVENT_FIELDS[name])
