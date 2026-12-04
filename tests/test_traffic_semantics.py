# Copyright 2026 - Foobucket

"""Exercise the consequences of scope filtering and published report state."""

from datetime import UTC, datetime

from custom_components.udot_utah.records import TrafficRecord
from custom_components.udot_utah.reports import get_aggregate_flag, get_report_phase, get_report_windows
from custom_components.udot_utah.scope import Scope

WORK_START = 1800000000
RESTRICTION_START = 1800003600
RESTRICTION_END = 1800007200


def _create_report(identifier, *, direction="NB", attributes=None):
    """Create a fictional segment crossing a north-south route near Salt Lake City."""
    return TrafficRecord(
        source="events",
        identifier=identifier,
        title="Synthetic I-15 roadwork",
        latitude=None,
        longitude=None,
        roadway="I-15",
        direction=direction,
        geometry=(((-112.00, 40.70), (-111.82, 40.70)),),
        attributes=attributes or {},
    )


def test_corridor_keeps_crossing_records_and_respects_known_direction():
    """Match a line crossing the corridor even when its vertices are outside the buffer."""
    scope = Scope.create(
        {
            "mode": "corridor",
            "corridor": {"type": "LineString", "coordinates": [[-111.92, 40.66], [-111.92, 40.74]]},
            "buffer_km": 1,
            "direction": "northbound",
            "record_limit": 1,
        }
    )
    records = (
        _create_report("one"),
        _create_report("two"),
        _create_report("opposite", direction="SB"),
    )

    assert [record.identifier for record in scope.select(records)] == ["one", "two"]


def test_unknown_closure_flag_preserves_uncertainty():
    """Retain an unknown flag unless another report explicitly indicates a full closure."""
    open_report = _create_report("open-report", attributes={"is_full_closure": False})
    unknown_report = _create_report("unknown-report")
    closed_report = _create_report("closed-report", attributes={"is_full_closure": True})

    assert get_aggregate_flag([open_report, unknown_report], "is_full_closure") is None
    assert get_aggregate_flag([open_report, unknown_report, closed_report], "is_full_closure") is True
    assert get_aggregate_flag([], "is_full_closure") is False


def test_explicit_restriction_uses_its_own_window():
    """Keep a dated nested restriction separate from the start of its larger project."""
    record = _create_report(
        "restriction",
        attributes={
            "start_date": WORK_START,
            "planned_end_date": RESTRICTION_END,
            "traffic_restrictions": (
                {"project_id": "Ramp work", "start_date": RESTRICTION_START, "end_date": RESTRICTION_END},
            ),
        },
    )

    window = get_report_windows(record)[0]
    assert window.start == datetime.fromtimestamp(RESTRICTION_START, UTC)
    assert get_report_phase(record, datetime.fromtimestamp(WORK_START, UTC)) == "scheduled"
    assert get_report_phase(record, window.start) == "within_published_window"
    assert window.title == record.title
    assert "Project: Ramp work" in window.description


def test_nonrecurring_intervals_accept_milliseconds_and_an_actual_end_date():
    """Keep exact published bounds even when the optional recurrence field is text."""
    report = _create_report(
        "known-window",
        attributes={
            "start_date": WORK_START * 1000,
            "end_date": RESTRICTION_END * 1000,
            "recurrence": "None",
        },
    )
    (window,) = get_report_windows(report)
    assert window.end == datetime.fromtimestamp(RESTRICTION_END, UTC)
    assert get_report_phase(report, window.end, windows=(window,)) == "past_published_window"
