# Copyright 2026 - Foobucket
"""Departure comparisons, including noisy data, local-time boundaries and upgrade contracts."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from random import Random

import probatio
import pytest
from homeassistant.exceptions import ServiceValidationError
from test_home_assistant import _add_scope, hass, udot_api
from test_v2facts import _NOW, _TS, _trip

from custom_components.udot_utah import actions, planner
from custom_components.udot_utah.options import validate_options
from custom_components.udot_utah.reports import ReportWindow

__all__ = ["hass", "udot_api"]


def _event(identifier, *windows):
    """Produce second-resolution input from minute offsets relative to the test clock."""
    return {
        "Id": identifier,
        "IsFullClosure": True,
        "TrafficRestrictions": [{"StartDate": _TS + 60 * a, "EndDate": _TS + 60 * b} for a, b in windows],
    }


def _plan(trip, minutes=35, language="en"):
    return planner.plan_trips({"only": trip}, _NOW, _NOW, language, minutes, (0, 15, 30))["trips"]["only"][
        "plan"
    ]


def test_drive_boundaries():
    """A 35-minute drive crossing three overlapping restrictions never double counts."""
    trip = _trip(
        events=[
            _event(1, (20, 35), (30, 50), (37, 45)),
            _event(2),
            {"Id": 3},
            {"Id": 4, "IsFullClosure": False},
        ]
    )
    choices = _plan(trip)["choices"]
    assert [r["records"][0]["overlap_seconds"] for r in choices] == [900, 1800, 1200]
    assert choices[0]["records"][0]["interval_count"] == 1
    assert choices[0]["unknown_flags"] == choices[0]["unknown_timing"] == 1
    assert choices[0]["next_boundary"] == (_NOW + timedelta(minutes=20)).isoformat()
    # Explicitly asking for an instant must override the saved duration.
    trip = replace(trip, options={"duration_minutes": 75})
    assert _plan(trip, None)["duration_minutes"] == 75
    assert _plan(trip, 0)["choices"][0]["overlaps"] == 0
    assert _plan(trip, 20)["choices"][0]["overlaps"] == 0
    assert _plan(_trip(events=[_event(1, (-20, 0))]))["choices"][0]["overlaps"] == 0
    assert _plan(_trip(events=[_event(1, (0, 1))]), 0)["choices"][0]["overlaps"] == 1
    records = trip.feeds["events"].matches
    signature = planner.overlap_signature(records, _NOW, 35)
    assert planner.overlap_signature(records[::-1], _NOW, 35) == signature
    assert planner.overlap_signature(records, _NOW, 15) != signature


def test_union_matches_discrete_oracle():
    """Compare the interval code to an independent minute-by-minute reference."""
    rng = Random(87)
    start = datetime(2027, 3, 14, 8, 45, tzinfo=UTC)

    def t(minute):
        return start + timedelta(minutes=minute)

    for _ in range(150):
        bounds = sorted((i, i + rng.randrange(1, 30)) for i in rng.choices(range(-30, 90), k=12))
        minutes = rng.randrange(1, 90)
        windows = [
            ReportWindow(start=t(a), end=t(b), title="Construction", description="") for a, b in bounds
        ]
        spans = planner._intersection(windows, start, t(minutes))
        expected = sum(any(a <= i < b for a, b in bounds) for i in range(minutes))
        assert sum((b - a).total_seconds() for a, b in spans) == expected * 60


def test_coverage_and_membership():
    """Only assert route membership when every trip has complete event data."""
    a = _trip(events=[_event(i, (1, 15)) for i in range(1, 22)])
    b = _trip(events=[_event(1, (1, 15))])
    c = replace(_trip(events=[]), options={"direction": "westbound"})
    trips = {"A": a, "B": b, "C": c}

    def compare():
        return planner.plan_trips(trips, _NOW, _NOW, "es", 20, (0,))["trips"]["A"]["plan"]

    requested = planner.plan_trips(trips, _NOW, _NOW, "en", 20, (0,), "21")
    assert requested["trips"]["A"]["plan"]["choices"][0]["requested_overlap"] is True
    assert requested["trips"]["B"]["plan"]["choices"][0]["requested_overlap"] is False
    result = compare()
    assert result["different_filters"] and not result["different_snapshots"]
    row = result["choices"][0]
    assert row["records"][0]["trips"] == ["A", "B"] and row["omitted_details"] == 13
    assert row["records"][1]["trips"] == ["A"]
    trips["C"] = _trip(alerts=[])
    assert compare()["choices"][0]["records"][0]["trips"] is None
    assert _plan(trips["C"])["status"] == "disabled"
    bad = replace(b.feeds["events"].snapshot, is_available=False, rejected_rows=1)
    incomplete = replace(b, feeds={"events": replace(b.feeds["events"], snapshot=bad)})
    assert _plan(incomplete)["status"] == "incomplete"
    assert _plan(incomplete)["choices"][0]["overlaps"] is None


def test_evidence_beyond_caps():
    """Travel order and the first important report survive truncation and unit conversion."""
    trip = _trip(
        roadconditions=[{"Id": i, "RoadCondition": "Dry" if i < 15 else "Ice"} for i in range(20)],
        messagesigns=[{"Id": 1, "Messages": ["A<br>B", "C"]}],
        alerts=[{"Id": 1, "HighImportance": True, "Message": "Example"}],
        events=[
            dict(
                _event(1, (0, 15)),
                LanesAffected="Left",
                MPStart="23",
                NumberOfTotalLanes=3,
                DetourInstructions="Exit 27",
                Restrictions=[
                    {"Width": 10, "Length": "unknown", "Weight": 4, "Speed": 50},
                    {"Height": "10 ft"},
                ],
            ),
            {"Id": 2, "Restrictions": {"Speed": 70}},
        ],
        forecast=[
            {
                "Id": 1,
                "ForecastInfo": [{"Condition": "Green"}] * 5
                + [{"Timeframe": "Evening", "Condition": "Red", "ConditionReason": "Snow"}],
            },
            {"Id": 2, "ForecastInfo": [{"Condition": "Yellow"}]},
        ],
    )
    data = _plan(trip)["evidence"]
    assert data["roadconditions"]["records"][-1]["id"] == "15"
    assert data["roadconditions"]["omitted_details"] == 15
    assert data["forecast"]["records"][0]["details"][-1] == "Evening · Red · Snow"
    assert data["messagesigns"]["records"][0]["details"][-1] == "C"
    assert data["alerts"]["records"][0]["adverse"]
    lines = data["events"]["records"][0]["details"]
    assert any("unverified" in field for field in lines)
    assert any("mph" in field for field in lines)
    spanish = _plan(replace(trip, metric=True), language="es")["evidence"]
    limits = {item["field"]: item for item in spanish["events"]["records"][0]["limits"]}
    assert "length" not in limits and limits["width"]["unit"] == "m"
    assert limits["width"]["value"] == pytest.approx(3.048)
    assert any("km/h" in field for field in spanish["events"]["records"][0]["details"])


def test_bounded_response(monkeypatch):
    """Drop details before ever dropping matching counts or scheduled choices."""
    monkeypatch.setattr(actions, "_RESPONSE_BYTES", 10)
    trip = _trip(events=[_event(1, (0, 20))])
    row = actions._plan({"A": trip}, _NOW, _NOW, {"language": "en", "duration_minutes": 15})["plan"][
        "choices"
    ][0]
    assert row["omitted_details"] == row["overlaps"] == 1 and not row["records"]
    assert actions._minutes(35.0) == 35
    for value in [False, -1, 721, 2.3]:
        with pytest.raises(ValueError):
            validate_options({"duration_minutes": value})
        with pytest.raises(probatio.Invalid):
            actions._minutes(value)
    for value in [[], ["0", 0], [0, 1, 2, 3], ["2.4"], None]:
        with pytest.raises(probatio.Invalid):
            actions._offsets(value)


async def test_action_choices(hass, udot_api):
    """Exercise both native pickers and legacy list input on a running Core instance."""
    a = await _add_scope(hass, "First", ["events"], record_limit=1)
    b = await _add_scope(hass, "Second", ["events"], record_limit=1)

    async def run(name, **params):
        return await hass.services.async_call("udot_utah", name, params, blocking=True, return_response=True)

    summary = await run(
        "get_trip_summary",
        config_entry_id=a.entry_id,
        offsets=["0", 15, 30],
        duration_minutes=45,
        departure="2027-11-07T01:50:00-06:00",
    )
    assert summary["plan"]["choices"][1]["departure"] == "2027-11-07T08:05:00+00:00"
    comparison = await run("compare_trips", trip_1=a.entry_id, trip_2=b.entry_id, duration_minutes=20)
    assert comparison["trips"][a.entry_id]["plan"]["duration_minutes"] == 20
    legacy = await run("compare_trips", config_entry_ids=[a.entry_id, b.entry_id])
    assert "plan" not in legacy["trips"][a.entry_id]
    for args in (
        {"trip_1": a.entry_id},
        {"trip_1": b.entry_id, "config_entry_ids": [a.entry_id, b.entry_id]},
    ):
        with pytest.raises(ServiceValidationError):
            await run("compare_trips", **args)


def test_map_distinguishes_location_and_omissions():
    """A report lacking geometry is searchable as a report but never a phantom marker."""
    trip = _trip(
        events=[
            {
                "Id": 1,
                "Latitude": 40.75,
                "Longitude": -111.9,
                "Location": "Summit",
                "MPStart": 5,
                "MPEnd": "8",
            },
            {"Id": 2, "Location": "Unmapped"},
            {"Id": 3, "Latitude": 40.76, "Longitude": -111.9},
        ]
    )
    data = actions.get_geojson(trip.feeds, limit=1)
    assert data["unmapped"] == data["omitted"] == 1
    labels = data["features"][0]["properties"]
    assert labels["location"] == "Summit" and labels["mp_start"] == 5 and labels["mp_end"] == "8"
