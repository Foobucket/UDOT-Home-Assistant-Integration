# Copyright 2026 - Foobucket
"""Exercise trip facts against complete, partial and changing UDOT snapshots."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from json import dumps
from pathlib import Path
from unittest.mock import Mock

import probatio
import pytest
from homeassistant.auth.const import GROUP_ID_READ_ONLY
from homeassistant.core import Context, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.script import Script
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util.yaml import parse_yaml
from test_actions import _feed
from test_entity_lifecycle import _refresh
from test_home_assistant import _add_scope, _entity, hass, udot_api

from custom_components.udot_utah import actions, changes, records, reports
from custom_components.udot_utah.definitions import DOMAIN
from custom_components.udot_utah.records import normalize_records
from custom_components.udot_utah.scope import Scope
from custom_components.udot_utah.summaries import (
    Trip,
    closures,
    compare_trips,
    forecast,
    trip_summary,
    winter,
)

__all__ = ["hass", "udot_api"]

_NOW = datetime(2027, 2, 1, tzinfo=UTC)
_TS = int(_NOW.timestamp())


def _trip(**rows):
    """Simulate a scope that matches all test fixtures without per-report entities."""
    scope = Mock(mode="corridor", rules={})
    scope.distance_km.return_value = 1.609344
    return Trip({s: _feed(normalize_records(s, values)) for s, values in rows.items()}, scope, {}, False)


def test_compare_unique_events():
    """Count each distinct overlap once and suppress differences when coverage is missing."""
    trips = {
        "west": _trip(events=[{"Id": 1}, {"Id": 2}, {"Id": 3}]),
        "east": _trip(events=[{"Id": 1}, {"Id": 2}, {"Id": 4}]),
        "spur": _trip(events=[{"Id": 1}]),
    }
    result = compare_trips(trips, _NOW, _NOW, "en")
    assert result["shared_events"] == 2
    assert result["unique_events"] == {"west": 1, "east": 1, "spur": 0}
    trips["north"] = _trip(alerts=[])
    incomplete = compare_trips(trips, _NOW, _NOW, "es")
    assert incomplete["shared_events"] is None and incomplete["unique_events"] is None


def test_all_matches_and_schedule():
    """Find the 21st and 201st records regardless of the detail or entity budget."""
    rows = [{"Id": i, "IsFullClosure": False} for i in range(1, 202)]
    rows[20].update(IsFullClosure=True, RoadwayName="SR-190", Recurrence="Daily")
    rows[200].update(
        IsFullClosure=True,
        RoadwayName="I-80",
        TrafficRestrictions=[
            {"StartDate": _TS, "EndDate": _TS + 60},
            {"StartDate": _TS + 120, "EndDate": _TS + 180},
        ],
    )
    rows.append({"Id": 202})
    trip = _trip(events=rows, alerts=[{"Id": 1, "HighImportance": True, "Regions": ["Valley"]}])
    result = trip_summary(trip, _NOW, _NOW, "en")
    counts = result["sources"]["events"]["full_closures"]
    assert [r["roadway"] for r in counts["records"]] == ["I-80", "SR-190"]
    assert counts["unknown"] == counts["unknown_flags"] == counts["within_published_window"] == 1
    assert "high-importance" in result["summary"] and "unknown" in result["summary"]
    assert counts["next_start"] == (_NOW + timedelta(minutes=2)).isoformat()
    brief = actions.get_briefing(trip.feeds, limit=20)["sources"]["events"]
    assert brief["is_full_closure_reported"] and len(brief["records"]) == 20
    assert all(not row["attributes"]["is_full_closure"] for row in brief["records"])
    wording = trip_summary(trip, _NOW, _NOW + timedelta(minutes=1), "es")["summary"]
    assert "Programados: 1" in wording and "aviso importante" in wording
    assert closures(trip.feeds["events"].matches, _NOW + timedelta(minutes=3))["past_published_window"] == 1
    assert actions.get_report(trip.feeds, source="alerts", record_id=1)["record"]["attributes"][
        "regions"
    ] == ["Valley"]


def test_recent_eligibility_and_measurement_aliases():
    """Boundaries are half-open and missing evidence never becomes a zero observation."""
    trip = _trip(
        weatherstations=[
            {"Id": 1, "LastUpdated": _TS - 1800, "SurfaceTemp": 1},
            {"Id": 2, "LastUpdated": _TS - 2, "SurfaceTemp": 32, "WindSpeedGust": 11},
            {"Id": 3, "LastUpdated": _TS - 2, "SurfaceTemp": 35, "WindSpeedGust": 30},
            {"Id": 4, "LastUpdated": _TS + 1, "SurfaceTemp": -15},
            {"Id": 5, "LastUpdated": _TS, "SurfaceTemp": "unknown"},
        ],
        mountainpasses=[
            {
                "Id": 1,
                "LastUpdated": _TS,
                "WindSpeedAvg": "0",
                "WindSpeed": 15,
                "WindGust": 25,
                "WindSpeedGust": "36 mph",
                "Visibility": 2,
            },
            {"Id": 2, "LastUpdated": _TS, "WindSpeedGust": "n/a", "WindGust": 34},
        ],
        snowplows=[
            {"Id": 1, "LastUpdated": _TS, "Longitude": -111.9, "Latitude": 40.75},
            {"Id": 2, "LastUpdated": _TS},
        ],
    )
    data = winter(trip, _NOW)
    assert data["lowest_surface"]["eligible"] == 2
    assert data["pavement_freezing"]["value"] is True
    assert data["highest_gust"]["value"] == 30
    assert data["highest_pass_gust"]["value"] == 36
    assert trip.feeds["mountainpasses"].matches[0].attributes["wind_speed"] == 0
    assert trip.feeds["mountainpasses"].matches[0].alias_conflicts == 2
    assert data["recent_plows"]["value"] == data["nearest_plow"]["value"] == 1
    metric = trip_summary(replace(trip, metric=True), _NOW, _NOW, "es")
    assert "°C" in metric["summary"]
    assert metric["winter"]["lowest_visibility"]["value"] == pytest.approx(3.218688)
    assert metric["winter"]["pavement_freezing"]["value"] is True
    trip.scope.distance_km.return_value = None
    assert winter(trip, _NOW)["nearest_plow"]["value"] is None
    assert winter(trip, _NOW + timedelta(hours=2))["recent_plows"]["value"] is None
    assert winter(_trip(snowplows=[]), _NOW)["recent_plows"]["value"] == 0
    state, _ = changes._evaluate(trip, changes._State(), _NOW)
    assert state.due == _NOW + timedelta(seconds=1)


def test_nearest_plow_uses_its_coverage_override():
    """A pass corridor can be far from the main scope's center."""
    coverage = {
        "mode": "corridor",
        "corridor": {"type": "LineString", "coordinates": [[-111.65, 40.75], [-111.55, 40.75]]},
        "buffer_mi": 2,
    }
    scope = Scope.create(
        {
            "mode": "radius",
            "latitude": 40.75,
            "longitude": -111.9,
            "radius_mi": 3,
            "feed_options": {"snowplows": coverage},
        }
    )
    fixes = normalize_records(
        "snowplows",
        [
            {"Id": 1, "Longitude": -111.65, "Latitude": 40.75, "LastUpdated": _TS},
            {"Id": 2, "Longitude": -111.9, "Latitude": 40.75, "LastUpdated": _TS},
        ],
    )
    matches, _ = scope.project("snowplows", fixes)
    trip = Trip({"snowplows": _feed(matches)}, scope, {}, False)
    result = winter(trip, _NOW)
    assert result["recent_plows"]["value"] == 1
    assert result["nearest_plow"]["record_id"] == "1"
    assert result["nearest_plow"]["value"] == pytest.approx(0, abs=1e-6)
    assert result["nearest_plow"]["reference"] == "corridor"
    features = actions.get_geojson(trip.feeds, limit=5, include_plow_trails=True)["features"]
    assert [f["properties"]["geometry_role"] for f in features] == ["reported_position"]
    # A departing vehicle should quietly drop out of the count and distance.
    before, _ = changes._evaluate(trip, changes._State(), _NOW)
    empty = replace(trip, feeds={"snowplows": _feed(())})
    after, observed = changes._evaluate(empty, before, _NOW + timedelta(seconds=10))
    assert not observed and not after.phases
    assert after.readings["nearest_plow"]["value"] is None


def test_optional_fields_and_bounded_measurement_units():
    """An absent field and an omitted field are both distinct from a reported zero."""
    (segment,) = normalize_records("roadconditions", [{"Id": 1, "EncodedPolyline": ["??", ""]}])
    assert not segment.geometry and (segment.longitude, segment.latitude) == (0, 0)
    (peak,) = normalize_records("mountainpasses", [{"Id": 2, "WindSpeedGust": "21 mph"}])
    assert peak.attributes["wind_gust"] == 21 and peak.alias_conflicts == 0
    (stop,) = normalize_records("restareas", [{"Id": 2**64, "TruckStalls": 0}])
    assert "car_stalls" not in stop.attributes and stop.attributes["truck_stalls"] == 0
    assert reports.public_readings(stop, metric=False)[0]["id"] == str(2**64)
    assert reports.display_unit(peak.measurement_units["wind_gust"], metric=True) == "km/h"
    extra = {f"Other{i}": i for i in range(reports.DETAIL_ITEM_LIMIT)}
    (station,) = normalize_records("weatherstations", [{"Id": 4, **extra, "AirTemperature": 31}])
    fields, units = reports.public_readings(station, metric=True)
    assert "air_temperature" in station.measurement_units
    assert "air_temperature" not in fields and "air_temperature" not in units


def test_elapsed_window_across_a_gap():
    """Do not claim to have seen an active closure if its entire window was missed."""
    trip = _trip(
        events=[
            {
                "Id": 1,
                "IsFullClosure": True,
                "TrafficRestrictions": [
                    {"StartDate": _TS + 1},
                    {"StartDate": _TS + 2, "EndDate": _TS + 6},
                ],
            }
        ]
    )
    before, _ = changes._evaluate(trip, changes._State(), _NOW)
    assert before.due == _NOW + timedelta(seconds=2)
    feed = trip.feeds["events"]
    outage = replace(
        trip, feeds={"events": replace(feed, snapshot=replace(feed.snapshot, is_available=False))}
    )
    gap, _ = changes._evaluate(outage, before, _NOW + timedelta(seconds=1))
    after, observed = changes._evaluate(trip, gap, _NOW + timedelta(seconds=7))
    assert after.due is None
    assert [change.kind for change in observed] == ["feed_recovered"]


def test_forecast_partial_data_and_caps():
    """Preserve original relative periods, null timing and deterministic omission counts."""
    period = {"Timeframe": "Late", "Condition": "Yellow", "ConditionReason": "Ice"}
    trip = _trip(forecast=[{"Id": 1, "ForecastInfo": [period, {"Condition": "Green"}, period]}, {"Id": 2}])
    feed = trip.feeds["forecast"]
    filtered = forecast(feed, 2, "1")
    output = filtered["segments"][0]
    assert output["first_yellow_or_red"] == 0
    assert output["periods"] == [
        {"timeframe": "Late", "condition": "Yellow", "condition_reason": "Ice"},
        {"timeframe": None, "condition": "Green", "condition_reason": None},
    ]
    assert output["omitted_periods"] == 1
    assert forecast(feed, 1)["omitted_segments"] == 1
    assert "Check individual" in trip_summary(trip, _NOW, _NOW, "en")["summary"]
    partial = replace(feed, snapshot=replace(feed.snapshot, is_available=False, rejected_rows=1))
    result = trip_summary(replace(trip, feeds={"events": partial}), _NOW, _NOW, "en")
    assert (
        "Incomplete feeds: 1" in result["summary"] and result["sources"]["events"]["status"] == "incomplete"
    )
    assert "full_closures" not in result["sources"]["events"]
    # Supplementary Unicode requires two JSON escape sequences per character.
    text = "🚧" * 100
    periods = [{"Timeframe": text, "Condition": text, "ConditionReason": text}] * 4
    worst = _trip(
        forecast=[{"Id": str(i) + "🚧" * 250, "Roadway": text, "ForecastInfo": periods} for i in range(51)]
    )
    assert len(dumps(forecast(worst.feeds["forecast"], 200))) < 1024**2


def test_transition_order_gaps_and_schedules():
    """Report closures and alert importance changes once and preserve the last good scope."""
    trip = _trip(
        events=[{"Id": 1, "IsFullClosure": False}], alerts=[{"Id": 8, "HighImportance": False}], cameras=[]
    )
    old, emitted = changes._evaluate(trip, changes._State(), _NOW)
    assert not emitted
    more = _trip(
        events=[
            {"Id": 3},
            {"Id": 1, "IsFullClosure": True, "StartDate": _TS + 5, "EndDate": _TS + 10},
            {"Id": 2, "IsFullClosure": True},
        ],
        alerts=[{"Id": 8, "HighImportance": True}],
    )
    state, emitted = changes._evaluate(more, old, _NOW)
    assert [e.kind for e in emitted] == ["closure_escalated", "closure_reported", "priority_raised", "added"]
    assert state.due == _NOW + timedelta(seconds=5)
    state, emitted = changes._evaluate(more, state, state.due)
    assert [e.kind for e in emitted] == ["window_started"]
    state, emitted = changes._evaluate(more, state, state.due)
    assert [e.kind for e in emitted] == ["window_ended"] and state.due is None
    feed = more.feeds["events"]
    outage = replace(
        more, feeds={"events": replace(feed, snapshot=replace(feed.snapshot, is_available=False))}
    )
    state, emitted = changes._evaluate(outage, state, _NOW)
    assert [e.kind for e in emitted] == ["feed_failed"]
    state, emitted = changes._evaluate(outage, state, _NOW)
    assert not emitted
    back = replace(
        trip, feeds={**trip.feeds, "events": replace(trip.feeds["events"], snapshot=feed.snapshot)}
    )
    _, emitted = changes._evaluate(back, state, _NOW)
    assert [e.kind for e in emitted] == [
        "feed_recovered",
        "closure_withdrawn",
        "left_scope",
        "left_scope",
        "priority_lowered",
    ]
    assert all(e.after_gap for e in emitted[:4])
    _, emitted = changes._evaluate(trip, state, _NOW)
    assert sum(e.kind == "removed" for e in emitted) == 2


def test_edits_freshness_and_aging():
    """Detect timestamp refreshes, stale transitions, recurring schedule edits and forecast changes."""
    old = _trip(
        events=[{"Id": 1, "IsFullClosure": True}, {"Id": 2}],
        weatherstations=[{"Id": 1, "LastUpdated": _TS}, {"Id": 2}],
        forecast=[{"Id": 1, "ForecastInfo": [{"Condition": "Yellow"}]}],
    )
    state, _ = changes._evaluate(old, changes._State(), _NOW)
    new = _trip(
        events=[
            {"Id": 1, "IsFullClosure": True, "Description": "More lanes"},
            {"Id": 2, "StartDate": _TS, "EndDate": _TS + 10},
        ],
        weatherstations=[{"Id": 1, "LastUpdated": _TS + 1}, {"Id": 2}],
        forecast=[{"Id": 1, "ForecastInfo": [{"Condition": "Green"}]}],
    )
    state, emitted = changes._evaluate(new, state, _NOW + timedelta(seconds=1))
    assert [e.kind for e in emitted] == ["closure_updated", "schedule_changed", "updated", "updated"]
    _, emitted = changes._evaluate(new, state, _NOW + timedelta(hours=1))
    assert [e.kind for e in emitted] == ["window_ended", "stale"]


def test_aggregate_limits_and_invalid_dates(monkeypatch):
    """Fail closed for excessive expanded content and ambiguous departure times."""
    monkeypatch.setattr(records, "MAX_FEED_WINDOWS", 1)
    with pytest.raises(records.MalformedFeed, match="expanded"):
        normalize_records("events", [{"Id": 1, "TrafficRestrictions": [{}, {}]}])
    for invalid in ("2027-01-02", "bad", False):
        with pytest.raises(probatio.Invalid):
            actions._departure(invalid)


async def test_summary_entities_and_actions(hass, udot_api):
    """Use real registry names, permissions, observer updates and call validation."""
    reports, _, _ = udot_api
    reports["forecast"] = [{"Id": 5, "ForecastInfo": [{"Timeframe": "Morning", "Condition": "Green"}]}]
    reports["weatherstations"][0].update(SurfaceTemp=31, LastUpdated=int(datetime.now(UTC).timestamp()))
    entry = await _add_scope(hass, "Trips", ["events", "weatherstations", "forecast"], record_limit=1)
    other = await _add_scope(hass, "Other", ["events"], record_limit=1)
    cold = _entity(hass, entry, "binary_sensor", "weatherstations:pavement_freezing")
    count = _entity(hass, entry, "sensor", "events:closures_in_window")
    assert hass.states.get(cold.entity_id).state == "on"
    assert hass.states.get(count.entity_id).state == "0"

    async def call(name, **kwargs):
        return await hass.services.async_call(DOMAIN, name, kwargs, blocking=True, return_response=True)

    result = await call("get_forecast", config_entry_id=entry.entry_id, record_id=5)
    assert result["segments"][0]["periods"][0]["timeframe"] == "Morning"
    result = await call(
        "get_trip_summary", config_entry_id=entry.entry_id, departure="2027-02-01T01:00:00+01:00"
    )
    assert result["evaluated_at"] == _NOW.isoformat()
    result = await call("compare_trips", config_entry_ids=[entry.entry_id, other.entry_id])
    assert result["shared_events"] == 2
    with pytest.raises(ServiceValidationError):
        await call("compare_trips", config_entry_ids=[entry.entry_id] * 2)
    with pytest.raises(ServiceValidationError):
        await call("get_forecast", config_entry_id=other.entry_id)
    reports["weatherstations"][0].update(SurfaceTemp=37)
    await _refresh(hass, entry)
    assert hass.states.get(cold.entity_id).state == "off"
    entry.runtime_data.async_set_update_error(UpdateFailed("offline"))
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_healthy_projection_delivers_every_incident(hass, udot_api, monkeypatch):
    """A refresh with more than one delivery batch keeps its complete set of incidents."""
    reports, _, _ = udot_api
    reports["events"] = []
    notify = Mock()
    monkeypatch.setattr(changes, "async_notify", notify)
    entry = await _add_scope(hass, "Changes", ["events"], record_limit=1)
    reports["events"] = [{"Id": i, "IsFullClosure": True} for i in range(27)]
    await _refresh(hass, entry)
    assert notify.call_count == 27
    assert {call.args[3].identifier for call in notify.call_args_list} == {str(i) for i in range(27)}
    # The closure count is unchanged when one report's description is edited.
    reports["events"][0]["Description"] = "Lane update"
    await _refresh(hass, entry)
    assert notify.call_count == 28 and notify.call_args.args[4] == "closure_updated"


async def test_bounded_changes(hass, monkeypatch):
    """The explicit overflow event follows 200 public, location-free events."""
    fired = []
    hass.bus.async_listen(changes.TRAFFIC_CHANGE, callback(lambda event: fired.append(event.data)))
    delivery = Mock()
    monkeypatch.setattr(changes, "async_notify", delivery)
    batch = [changes._Change("events", "removed", False)] * 201
    changes._publish(hass, "scope", batch, _NOW)
    await changes._deliver(hass, "scope", batch, lambda: False)
    assert delivery.call_count == 201
    delivery.reset_mock()
    # Exercise each yield limit with a local clock, independent of test-host load.
    clock = Mock()
    clock.sleep = changes.asyncio.sleep
    monkeypatch.setattr(changes, "asyncio", clock)
    clock.get_running_loop.return_value.time.return_value = 0
    await changes._deliver(hass, "scope", batch, lambda: True)
    assert delivery.call_count == 25
    delivery.reset_mock()
    clock.get_running_loop.return_value.time.side_effect = [0, 0.004]
    await changes._deliver(hass, "scope", batch, lambda: True)
    assert delivery.call_count == 1
    await hass.async_block_till_done()
    assert len(fired) == 201 and fired[-1]["skipped"] == 1
    assert "latitude" not in fired[-1]


async def test_spoken_recipe_and_permissions(hass, udot_api):
    """Exercise the guide's action sequence without a microphone or a voice service."""
    owner = await hass.auth.async_create_user("Owner")
    guest = await hass.auth.async_create_user("Guest", group_ids=[GROUP_ID_READ_ONLY])
    entry = await _add_scope(hass, "Canyon", ["events"], record_limit=1)
    request = {"config_entry_id": entry.entry_id}
    for action, data in (
        ("get_trip_summary", request),
        ("get_forecast", request),
        ("compare_trips", {"config_entry_ids": [entry.entry_id, "other"]}),
    ):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN, action, data, blocking=True, return_response=True, context=Context(user_id=guest.id)
            )
    path = Path(__file__).parents[1] / "docs" / "automations.md"
    text = await hass.async_add_executor_job(path.read_text, "utf-8")
    recipe = text.split("## Ask Assist about a trip", 1)[1].split("```yaml", 1)[1].split("```", 1)[0]
    example = parse_yaml(
        recipe.replace("YOUR_ENTRY_ID", entry.entry_id).replace("YOUR_ADMIN_USER_ID", owner.id)
    )
    steps = cv.SCRIPT_SCHEMA([*example["conditions"], *example["actions"]])
    script = Script(hass, steps, "Spoken trip", "automation")

    async def run(user, language="es"):
        return await script.async_run(
            {"trigger": {"user_input": {"language": language, "context": {"user_id": user.id}}}}
        )

    assert "Cierres totales" in (await run(owner)).conversation_response
    answer = (await run(owner, "en")).conversation_response
    assert "Scheduled full closures" in answer and "twenty minutes" in answer
    assert "Canyon" not in answer
    assert "trip" not in (await run(guest)).variables
