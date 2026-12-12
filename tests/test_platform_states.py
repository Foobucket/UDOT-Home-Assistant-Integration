# Copyright 2026 - Foobucket

"""Check the native platform values used by Home Assistant dashboards and APIs."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_component import DATA_INSTANCES
from test_entity_lifecycle import _refresh
from test_home_assistant import _add_scope, _entity, hass, udot_api

from custom_components.udot_utah import camera
from custom_components.udot_utah.geo_location import _marker_position
from custom_components.udot_utah.records import normalize_records

__all__ = ["hass", "udot_api"]


def _loaded(hass, entry, domain, suffix):
    """Resolve the entity instance registered by the real Home Assistant platform."""
    registry_entry = _entity(hass, entry, domain, suffix)
    entity = hass.data[DATA_INSTANCES][domain].get_entity(registry_entry.entity_id)
    assert entity is not None
    return entity


async def test_sign_forecast_and_road_condition_text(hass, udot_api):
    """Publish rotating signs, an empty display and the first road-condition description."""
    reports, _, _ = udot_api
    reports["messagesigns"] = [
        {"Id": 1, "Messages": ["<MSG>WATCH FOR</MSG>", "", "<MSG>SNOWPLOWS</MSG>"]},
        {"Id": 2, "Messages": []},
        {"Id": 3, "Messages": None},
    ]
    reports["forecast"] = [{"Id": 4, "Roadway": "SR-210", "ForecastInfo": [{}]}]
    reports["roadconditions"] = [{"Id": 5, "RoadCondition": ["Wet", "Snow packed"]}]
    entry = await _add_scope(
        hass, "Canyon conditions", ["messagesigns", "forecast", "roadconditions"], record_limit=3
    )
    for suffix, expected in (
        ("messagesigns:1:report", "WATCH FOR / SNOWPLOWS"),
        ("messagesigns:2:report", "No message"),
        ("messagesigns:3:report", STATE_UNKNOWN),
        ("forecast:4:report", "SR-210 (4)"),
        ("roadconditions:5:report", "Wet"),
    ):
        assert hass.states.get(_entity(hass, entry, "sensor", suffix).entity_id).state == expected


async def test_unitless_rest_area_capacity(hass, udot_api):
    """Publish a valid stall count while an invalid capacity stays unknown."""
    reports, _, _ = udot_api
    reports["restareas"] = [
        {"Id": 7, "Location": "Northbound rest area", "CarStalls": "0", "TruckStalls": 12}
    ]
    entry = await _add_scope(hass, "Rest areas", ["restareas"], record_limit=1)
    cars = _loaded(hass, entry, "sensor", "restareas:7:car_stalls")
    trucks = _loaded(hass, entry, "sensor", "restareas:7:truck_stalls")
    assert cars.suggested_unit_of_measurement is None
    assert hass.states.get(cars.entity_id).state == "0"
    assert hass.states.get(trucks.entity_id).state == "12"
    reports["restareas"][0]["TruckStalls"] = "Unknown"
    await _refresh(hass, entry)
    assert hass.states.get(trucks.entity_id).state == STATE_UNKNOWN


async def test_removed_feed_clears_states_and_map_coordinates(hass, udot_api):
    """Drop stale report details, location, and closure flags when a scope loses its feed."""
    entry = await _add_scope(hass, "Event updates", ["events"], record_limit=2)
    report = _loaded(hass, entry, "sensor", "events:101:report")
    marker = _loaded(hass, entry, "geo_location", "events:101:map")
    health = _loaded(hass, entry, "binary_sensor", "events:feed_health")
    closure = _loaded(hass, entry, "binary_sensor", "events:is_full_closure")
    assert hass.states.get(health.entity_id).state == STATE_ON
    assert marker.distance == pytest.approx(0)
    assert report.extra_state_attributes["record_id"] == "101"

    entry.runtime_data.async_set_updated_data({})
    assert hass.states.get(health.entity_id).state == STATE_OFF
    assert hass.states.get(closure.entity_id).state == STATE_UNAVAILABLE
    assert closure.is_on is None
    assert report.native_value is None
    assert report.extra_state_attributes == {}
    assert marker.latitude is marker.longitude is marker.distance is None


async def test_optional_text_removed_from_pass(hass, udot_api):
    """Keep a descriptive pass observation while present and clear it when the pass disappears."""
    reports, _, _ = udot_api
    reports["mountainpasses"] = [{"Id": 11, "Name": "Pass summit", "Visibility": "Patchy fog"}]
    entry = await _add_scope(hass, "Summits", ["mountainpasses"], record_limit=1)
    visibility = _entity(hass, entry, "sensor", "mountainpasses:11:visibility")
    er.async_get(hass).async_update_entity(visibility.entity_id, disabled_by=None)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    reading = _loaded(hass, entry, "sensor", "mountainpasses:11:visibility")
    assert hass.states.get(reading.entity_id).state == "Patchy fog"
    reports["mountainpasses"].clear()
    await _refresh(hass, entry)
    assert reading.native_value is None
    assert hass.states.get(reading.entity_id).state == STATE_UNAVAILABLE


async def test_calendar_window_ends_before_first_work_starts(hass, udot_api):
    """A date range ending exactly at the first work window excludes it."""
    reports, _, _ = udot_api
    starts = datetime.fromtimestamp(reports["events"][1]["StartDate"], UTC)
    entry = await _add_scope(hass, "Work calendar", ["events"], record_limit=2)
    calendar = _loaded(hass, entry, "calendar", "events:published_windows")
    assert await calendar.async_get_events(hass, starts - timedelta(days=1), starts) == []
    events = await calendar.async_get_events(hass, starts, starts + timedelta(minutes=1))
    assert [(event.start, event.end) for event in events] == [(starts, starts + timedelta(hours=1))]


def test_stationary_line_and_plow_trail_do_not_move_the_marker():
    """Repeated vertices share a position; a plow's historical trail cannot locate it."""
    (report,) = normalize_records("events", [{"Id": 1}])
    point = (-111.91, 40.76)
    line = replace(report, geometry=((point, point),))
    assert _marker_position(line) == (point[1], point[0])
    assert _marker_position(replace(line, source="snowplows")) is None
    assert _marker_position(report) is None


async def test_camera_disabled_while_still_is_downloading(hass, udot_api, monkeypatch):
    """Discard an in-flight still when the provider disables its view."""
    reports, _, client = udot_api
    entry = await _add_scope(hass, "Camera updates", ["cameras"], record_limit=1)
    view = _loaded(hass, entry, "camera", "cameras:303:view:404")
    original_name = view.name
    entered, release = asyncio.Event(), asyncio.Event()
    download = camera._ImageTransport._async_download

    async def delayed_download(transport, url):
        entered.set()
        await release.wait()
        return await download(transport, url)

    monkeypatch.setattr(camera._ImageTransport, "_async_download", delayed_download)
    pending = asyncio.create_task(view.async_camera_image())
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        # Cancel one actual viewer without canceling the shared upstream fetch.
        started = asyncio.Event()

        async def second_viewer():
            started.set()
            return await view.async_camera_image()

        viewer = asyncio.create_task(second_viewer())
        await started.wait()
        viewer.cancel()
        with pytest.raises(asyncio.CancelledError):
            await viewer
        reports["cameras"][0]["Views"][0]["Status"] = "Disabled"
        await _refresh(hass, entry, is_waiting_for_entities=False)
    finally:
        release.set()
    assert await pending is None
    assert not view.available
    assert await view.async_camera_image() is None
    assert len(client.requests) == 1
    with pytest.raises(web.HTTPServiceUnavailable):
        await view.handle_async_still_stream(make_mocked_request("GET", "/snapshot"), 1)
    reports["cameras"][0]["Views"].clear()
    await _refresh(hass, entry)
    assert view.name == original_name
