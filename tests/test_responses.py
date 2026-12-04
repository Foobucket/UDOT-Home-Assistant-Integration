# Copyright 2026 - Foobucket
"""Exercise response limits without dropping the scope totals used by automations."""

from dataclasses import replace

from custom_components.udot_utah import actions
from custom_components.udot_utah.coordinator import ScopeFeed
from custom_components.udot_utah.gateway import FeedSnapshot
from custom_components.udot_utah.records import normalize_records


def test_large_line_does_not_truncate_smaller_features(monkeypatch):
    records = normalize_records(
        "events",
        [
            {"ID": 1, "Name": "Long road"},
            {"ID": 2, "Name": "Reported position", "Latitude": 40.72, "Longitude": -111.82},
        ],
    )
    line = ((-112.0, 40.7), (-111.9, 40.7), (-111.8, 40.7))
    records = (replace(records[0], geometry=(line,)), records[1])
    feed = ScopeFeed(FeedSnapshot(records, True), records, (), {})
    monkeypatch.setattr(actions, "_POSITION_LIMIT", 2)
    export = actions.get_geojson({"events": feed}, limit=5)
    assert export["omitted"] == 1
    assert [f["geometry"] for f in export["features"]] == [{"type": "Point", "coordinates": [-111.82, 40.72]}]


def test_payload_limit_preserves_closure_counts_and_health(monkeypatch):
    reports = normalize_records("events", [{"ID": 1, "Name": "Closed road", "IsFullClosure": True}])
    healthy = ScopeFeed(FeedSnapshot(reports, True), reports, (), {})
    outage = ScopeFeed(FeedSnapshot(error="Unavailable"), (), (), {})
    monkeypatch.setattr(actions, "_RESPONSE_BYTES", 10)
    results = actions.get_briefing({"events": healthy, "alerts": outage}, limit=10)["sources"]
    assert results["events"]["records"] == []
    assert results["events"]["is_full_closure_reported"] is True
    assert results["events"]["matching_records"] == results["events"]["omitted_records"] == 1
    assert results["alerts"]["matching_records"] is None
    result = actions.get_report({"events": healthy}, source="events", record_id="1")
    assert result["found"] is True
    assert result["record"]["details_omitted"] is True
