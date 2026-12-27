# Copyright 2026 - Foobucket
"""Check the geographic and completeness boundaries of the public change event."""

from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import Mock

from custom_components.udot_utah.coordinator import (
    REPORT_CHANGED,
    REPORT_EVENT_LIMIT,
    REPORT_OVERFLOW,
    ScopeFeed,
    TrafficCoordinator,
    _with_changes,
)
from custom_components.udot_utah.gateway import FeedSnapshot
from custom_components.udot_utah.records import normalize_records


def _report(identifier, **fields):
    """Make an agency-shaped report with a stable numeric ID."""
    return normalize_records("events", [{"ID": identifier, "Description": "Lane closure", **fields}])[0]


def _observer():
    """Record bus events from the same callback that entry setup registers."""
    feeds = {}
    bus = Mock()
    coordinator = SimpleNamespace(
        hass=SimpleNamespace(bus=bus),
        last_update_success=True,
        config_entry=SimpleNamespace(entry_id="commute"),
        _last_diff={},
        _remaining_events=REPORT_EVENT_LIMIT,
        _omitted=0,
        _interim=False,
        get_feed=feeds.get,
    )

    def publish(statewide, matches=None, *, complete=True):
        """Publish new immutable snapshots, then return events from this refresh only."""
        if matches is None:
            matches = statewide
        feeds["events"] = _with_changes(
            ScopeFeed(FeedSnapshot(tuple(statewide), complete), tuple(matches), (), {}), feeds.get("events")
        )
        bus.reset_mock()
        coordinator._remaining_events = REPORT_EVENT_LIMIT
        TrafficCoordinator.async_publish_report_changes(coordinator)
        return [call.args for call in bus.async_fire.call_args_list]

    return publish


def test_change_events_distinguish_coverage_from_withdrawal():
    """A temporary outage, a scope exit and a statewide withdrawal mean different things."""
    publish = _observer()
    old = _report(7, RoadwayName="I-15", IsFullClosure=True, LastUpdated=100)
    assert publish([old]) == []
    assert publish([replace(old, attributes={**old.attributes, "last_updated": 200})]) == []
    changed = replace(old, title="Bridge work")
    assert [data["change"] for _, data in publish([changed])] == ["updated"]
    assert publish([], complete=False) == []
    ((kind, departure),) = publish([changed], [])
    assert kind == REPORT_CHANGED
    assert (departure["change"], departure["title"], departure["roadway"], departure["is_full_closure"]) == (
        "left_scope",
        "Bridge work",
        "I-15",
        True,
    )
    assert publish([changed], []) == []
    assert [data["change"] for _, data in publish([changed])] == ["added"]
    assert [data["change"] for _, data in publish([])] == ["removed"]


def test_change_event_overflow_does_not_replay():
    """The cap bounds bus traffic while the baseline advances for all changes."""
    publish = _observer()
    assert publish([]) == []
    statewide = [_report(i) for i in range(1, 208)]
    events = publish(statewide)
    assert len(events) == 201
    assert all(kind == REPORT_CHANGED for kind, _ in events[:-1])
    assert events[-1] == (REPORT_OVERFLOW, {"config_entry_id": "commute", "skipped": 7})
    assert publish(statewide) == []


def test_single_budget_across_event_and_alert_feeds():
    """The two sources share one bus limit, including partially fitting batches."""
    bus = Mock()
    feeds = {}
    for source in ("events", "alerts"):
        reports = tuple(_report(i) for i in range(101))
        feeds[source] = ScopeFeed(
            FeedSnapshot(reports, True), reports, (), {}, transitions=tuple((r, "added") for r in reports)
        )
    coordinator = SimpleNamespace(
        hass=SimpleNamespace(bus=bus),
        last_update_success=True,
        config_entry=SimpleNamespace(entry_id="scope"),
        _last_diff={},
        _remaining_events=REPORT_EVENT_LIMIT,
        _omitted=0,
        _interim=False,
        get_feed=feeds.get,
    )
    TrafficCoordinator.async_publish_report_changes(coordinator)
    assert len(bus.async_fire.call_args_list) == 201
    assert bus.async_fire.call_args.args[1]["skipped"] == 2
