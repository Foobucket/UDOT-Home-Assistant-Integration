# Copyright 2026 - Foobucket

"""Exercise registry retirement, dynamic publication and native platform behavior."""

from __future__ import annotations

from asyncio import Event, wait_for
from datetime import UTC, datetime, timedelta

import pytest
from homeassistant.components.config.core import async_update_config
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity, async_should_expose
from homeassistant.const import (
    EVENT_CORE_CONFIG_UPDATE,
    STATE_OFF,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    UnitOfSpeed,
    UnitOfTemperature,
)
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import EntityPlatform
from homeassistant.setup import async_setup_component
from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
from test_home_assistant import _add_scope, _entity, hass, udot_api

from custom_components.udot_utah import entities, sensor
from custom_components.udot_utah.definitions import DOMAIN
from custom_components.udot_utah.geo_location import _marker_position
from custom_components.udot_utah.records import TrafficRecord

__all__ = ["hass", "udot_api"]


async def _refresh(hass, entry, *, is_waiting_for_entities: bool = True) -> None:
    """Run a synthetic poll without waiting on the UI refresh debouncer."""
    await entry.runtime_data.async_force_refresh()
    await entry.runtime_data.async_refresh()
    if is_waiting_for_entities:
        await hass.async_block_till_done(wait_background_tasks=True)


async def test_assistant_defaults_collision_and_user_override(hass, udot_api) -> None:
    """Retire automatic collision IDs while keeping entities explicitly exposed to Assist."""
    assert await async_setup_component(hass, "homeassistant", {})
    reports, _, _ = udot_api
    reports["events"][0]["Description"] = "Ramp closure"
    # Distinct labels that still slugify identically exercise HA's numeric suffix.
    # Exact display duplicates now receive their provider IDs before registration.
    reports["events"][1]["Description"] = "Ramp closure!"
    reports["events"].append(dict(reports["events"][0], ID=103, Description="Auxiliary roadwork"))
    entry = await _add_scope(hass, "Assist defaults", ["events"], record_limit=3)
    first = _entity(hass, entry, "sensor", "events:101:report")
    second = _entity(hass, entry, "sensor", "events:102:report")
    user = _entity(hass, entry, "sensor", "events:103:report")
    registry = er.async_get(hass)
    assert second.entity_id == f"{first.entity_id}_2"
    assert async_should_expose(hass, "conversation", second.entity_id) is False
    assert registry.async_get(second.entity_id).options["conversation"] == {"should_expose": False}
    async_expose_entity(hass, "conversation", user.entity_id, True)

    reports["events"].pop(0)
    await _refresh(hass, entry)
    assert registry.async_get(first.entity_id) is None
    reports["events"].clear()
    await _refresh(hass, entry)
    assert registry.async_get(second.entity_id) is None
    assert registry.async_get(user.entity_id).options["conversation"] == {"should_expose": True}


async def test_partial_rows_do_not_change_closure_or_prune_entities(hass, udot_api) -> None:
    """Keep old identities through malformed rows and label narrative reports incomplete."""
    reports, _, _ = udot_api
    entry = await _add_scope(hass, "Partial events", ["events"], record_limit=2)
    status = _entity(hass, entry, "binary_sensor", "events:feed_health")
    closure = _entity(hass, entry, "binary_sensor", "events:102:closure")
    first = _entity(hass, entry, "sensor", "events:101:report")
    second = _entity(hass, entry, "sensor", "events:102:report")
    original = reports["events"][0]
    reports["events"] = [
        dict(original, Description="Updated shoulder work"),
        {},
        # Supply a statewide snapshot with enough sound rows to accept one rejected row.
        *(dict(original, ID=number, Latitude=37.1) for number in range(200, 220)),
    ]

    await _refresh(hass, entry)
    assert hass.states.get(status.entity_id).state == STATE_OFF
    assert entry.runtime_data.get_feed("events").snapshot.rejected_rows == 1
    assert hass.states.get(closure.entity_id).state == STATE_UNAVAILABLE
    assert hass.states.get(first.entity_id).state == "Updated shoulder work"
    assert hass.states.get(second.entity_id).attributes["data_status"] == "incomplete"
    assert er.async_get(hass).async_get(second.entity_id).id == second.id


async def test_optional_measurement_keeps_registry_entry_when_reading_disappears(hass, udot_api) -> None:
    """Create a newly supported reading once and keep it after transient missing data."""
    reports, _, _ = udot_api
    entry = await _add_scope(hass, "Optional temperature", ["weatherstations"], record_limit=1)
    registry = er.async_get(hass)
    unique_id = f"{entry.entry_id}:weatherstations:505:surface_temp"
    assert registry.async_get_entity_id("sensor", DOMAIN, unique_id) is None
    reports["weatherstations"][0]["SurfaceTemp"] = "0 °F"
    await _refresh(hass, entry)
    reading = _entity(hass, entry, "sensor", "weatherstations:505:surface_temp")
    state = hass.states.get(reading.entity_id)
    assert state.attributes["unit_of_measurement"] == UnitOfTemperature.FAHRENHEIT
    assert float(state.state) == 0
    reports["weatherstations"][0]["SurfaceTemp"] = None
    await _refresh(hass, entry)
    assert hass.states.get(reading.entity_id).state == STATE_UNKNOWN
    assert registry.async_get(reading.entity_id).id == reading.id


async def test_station_unit_upgrade_preserves_user_preference_and_entity_identity(hass, udot_api) -> None:
    """Update old automatically selected units while honoring an explicit Home Assistant option."""
    entry = await _add_scope(hass, "US road weather", ["weatherstations"], record_limit=1)
    temperature = _entity(hass, entry, "sensor", "weatherstations:505:air_temperature")
    wind = _entity(hass, entry, "sensor", "weatherstations:505:wind_speed_avg")
    report = _entity(hass, entry, "sensor", "weatherstations:505:report")
    registry = er.async_get(hass)
    assert (
        hass.states.get(temperature.entity_id).attributes["unit_of_measurement"]
        == UnitOfTemperature.FAHRENHEIT
    )
    assert hass.states.get(wind.entity_id).attributes["unit_of_measurement"] == UnitOfSpeed.MILES_PER_HOUR
    registry.async_update_entity_options(
        temperature.entity_id, "sensor.private", {"suggested_unit_of_measurement": UnitOfTemperature.CELSIUS}
    )
    registry.async_update_entity_options(
        wind.entity_id, "sensor.private", {"suggested_unit_of_measurement": UnitOfSpeed.KILOMETERS_PER_HOUR}
    )
    registry.async_update_entity_options(
        wind.entity_id, "sensor", {"unit_of_measurement": UnitOfSpeed.KILOMETERS_PER_HOUR}
    )
    registry.async_update_entity_options(temperature.entity_id, "conversation", {"should_expose": False})
    await hass.async_block_till_done()
    assert (
        hass.states.get(temperature.entity_id).attributes["unit_of_measurement"] == UnitOfTemperature.CELSIUS
    )

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    migrated = registry.async_get(temperature.entity_id)
    assert migrated.id == temperature.id
    assert migrated.options["conversation"] == {"should_expose": False}
    assert (
        hass.states.get(temperature.entity_id).attributes["unit_of_measurement"]
        == UnitOfTemperature.FAHRENHEIT
    )
    assert registry.async_get(wind.entity_id).options["sensor.private"]["suggested_unit_of_measurement"] == (
        UnitOfSpeed.MILES_PER_HOUR
    )
    assert (
        hass.states.get(wind.entity_id).attributes["unit_of_measurement"] == UnitOfSpeed.KILOMETERS_PER_HOUR
    )
    assert hass.states.get(report.entity_id).attributes["measurement_units"] == {
        "air_temperature": UnitOfTemperature.FAHRENHEIT,
        "wind_speed_avg": UnitOfSpeed.MILES_PER_HOUR,
    }


async def test_units_follow_home_assistant_without_changing_a_shared_scope(hass, udot_api) -> None:
    """Change the same cached observations and actions for one scope without another download."""
    reports, requests, _ = udot_api
    reports["weatherstations"][0].update(AirTemperature="68 °F", WindSpeedAvg="10 mph", DewpointTemp="41")
    following = await _add_scope(
        hass, "Weather at home", ["weatherstations"], record_limit=1, unit_system="home_assistant"
    )
    fixed = await _add_scope(
        hass, "Weather in metric", ["weatherstations"], record_limit=1, unit_system="metric"
    )
    ids = {
        entry.entry_id: {
            field: _entity(hass, entry, "sensor", f"weatherstations:505:{field}").entity_id
            for field in ("air_temperature", "wind_speed_avg", "report", "dewpoint_temp")
        }
        for entry in (following, fixed)
    }
    registry = er.async_get(hass)
    registry.async_update_entity(ids[following.entry_id]["dewpoint_temp"], disabled_by=None)
    assert await hass.config_entries.async_reload(following.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    custom = ids[fixed.entry_id]["air_temperature"]
    registry.async_update_entity_options(
        custom, "sensor", {"unit_of_measurement": UnitOfTemperature.FAHRENHEIT}
    )
    await hass.async_block_till_done()
    request_count = len(requests)

    async def check(entry, *, metric):
        """Verify both native registry conversion and per-scope report serialization."""
        entity_ids = ids[entry.entry_id]
        temp_unit, wind_unit = ("°C", "km/h") if metric else ("°F", "mph")
        temp, wind = (20, 16.09344) if metric else (68, 10)
        state = hass.states.get(entity_ids["air_temperature"])
        assert state.attributes["unit_of_measurement"] == ("°F" if entry is fixed else temp_unit)
        assert float(state.state) == pytest.approx(68 if entry is fixed else temp)
        speed = hass.states.get(entity_ids["wind_speed_avg"])
        assert speed.attributes["unit_of_measurement"] == wind_unit
        assert float(speed.state) == pytest.approx(wind, abs=0.1)
        entity_details = hass.states.get(entity_ids["report"]).attributes
        assert entity_details["report"]["air_temperature"] == pytest.approx(temp)
        assert entity_details["report"]["wind_speed_avg"] == pytest.approx(wind)
        assert entity_details["measurement_units"]["air_temperature"] == temp_unit
        for service in ("get_report", "get_briefing"):
            data = {"config_entry_id": entry.entry_id}
            if service == "get_report":
                data.update(source="weatherstations", record_id=505)
            response = await hass.services.async_call(
                DOMAIN, service, data, blocking=True, return_response=True
            )
            detail = (
                response["record"]
                if service == "get_report"
                else response["sources"]["weatherstations"]["records"][0]
            )
            assert detail["attributes"]["air_temperature"] == pytest.approx(temp)
            assert detail["attributes"]["wind_speed_avg"] == pytest.approx(wind)
            assert detail["measurement_units"] == entity_details["measurement_units"]

    await check(following, metric=True)
    assert hass.states.get(ids[following.entry_id]["dewpoint_temp"]).state == "5 °C"
    assert hass.states.get(custom).state != STATE_UNAVAILABLE
    # Use the same update path as Settings > System, including the optional
    # refresh of Home Assistant's saved unit suggestions for registered sensors.
    await async_update_config(hass, {"unit_system": "us_customary", "update_units": True})
    await hass.async_block_till_done(wait_background_tasks=True)
    await check(following, metric=False)
    await check(fixed, metric=True)
    assert hass.states.get(ids[following.entry_id]["dewpoint_temp"]).state == "41 °F"
    assert len(requests) == request_count


async def test_event_only_scope_rewrites_posted_limits_on_system_change(hass, udot_api) -> None:
    """Refresh cached event attributes when system units change in a scope without station sensors."""
    rows, requests, _ = udot_api
    rows["events"][0]["Restrictions"] = {"Width": 10.0}
    entry = await _add_scope(hass, "Bridge work", ["events"], record_limit=2, unit_system="home_assistant")
    report = _entity(hass, entry, "sensor", "events:101:report")
    before = hass.states.get(report.entity_id)
    count = len(requests)
    assert before.attributes["report"]["restrictions"]["width"] == pytest.approx(3.048)
    assert before.attributes["measurement_units"] == {"restrictions.width": "m"}
    hass.config.units = US_CUSTOMARY_SYSTEM
    hass.bus.async_fire(EVENT_CORE_CONFIG_UPDATE)
    await hass.async_block_till_done(wait_background_tasks=True)
    after = hass.states.get(report.entity_id)
    assert after.attributes["report"]["restrictions"]["width"] == pytest.approx(10)
    assert after.attributes["measurement_units"] == {"restrictions.width": "ft"}
    assert after.state == before.state and len(requests) == count


async def test_unchanged_reports_are_not_written_again(hass, udot_api) -> None:
    """A refreshed timestamp and other changed rows do not republish an unchanged report."""
    reports, _, _ = udot_api
    entry = await _add_scope(hass, "Stable report states", ["events"], record_limit=2)
    first = _entity(hass, entry, "sensor", "events:101:report")
    timestamp = _entity(hass, entry, "sensor", "events:last_fetch")
    first_write = hass.states.get(first.entity_id).last_reported
    last_fetch = hass.states.get(timestamp.entity_id).last_reported
    reports["events"][1]["Description"] = "New ramp report"

    await _refresh(hass, entry)
    assert hass.states.get(first.entity_id).last_reported == first_write
    assert hass.states.get(timestamp.entity_id).last_reported > last_fetch


async def test_enabled_optional_marker_is_retained(hass, udot_api) -> None:
    """Keep an explicitly enabled map entry as its weather station leaves the feed."""
    reports, _, _ = udot_api
    entry = await _add_scope(hass, "Optional map", ["weatherstations"], record_limit=1)
    registry = er.async_get(hass)
    marker = _entity(hass, entry, "geo_location", "weatherstations:505:map")
    assert marker.disabled_by == er.RegistryEntryDisabler.INTEGRATION
    registry.async_update_entity(marker.entity_id, disabled_by=None)

    reports["weatherstations"] = []
    await _refresh(hass, entry)
    assert registry.async_get(marker.entity_id).id == marker.id
    assert registry.async_get(marker.entity_id).disabled_by is None


async def test_pending_add_is_reconciled_after_newer_snapshot(hass, udot_api, monkeypatch) -> None:
    """Retire a report removed while its first Home Assistant platform add was pending."""
    reports, _, _ = udot_api
    entry = await _add_scope(hass, "Rapid snapshot", ["events"], record_limit=3)
    original_add = EntityPlatform.async_add_entities
    entered, release = Event(), Event()

    async def slow_add(platform, new_entities, *args, **kwargs) -> None:
        batch = list(new_entities)
        if any(entity.unique_id.endswith(":999:report") for entity in batch):
            entered.set()
            await release.wait()
        await original_add(platform, batch, *args, **kwargs)

    monkeypatch.setattr(EntityPlatform, "async_add_entities", slow_add)
    original_reports = reports["events"]
    reports["events"] = [*original_reports, dict(original_reports[0], ID=999, Description="Brief roadwork")]
    try:
        await _refresh(hass, entry, is_waiting_for_entities=False)
        await wait_for(entered.wait(), timeout=5)
        reports["events"] = original_reports
        await _refresh(hass, entry, is_waiting_for_entities=False)
    finally:
        release.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (
        er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}:events:999:report")
        is None
    )
    assert not any("brief_roadwork" in state.entity_id for state in hass.states.async_all("sensor"))


async def test_unused_source_cleanup_preserves_customized_devices(hass, udot_api) -> None:
    """Remove an unconfigured source device while retaining one with a user label."""
    entry = await _add_scope(
        hass, "Source selection", ["alerts", "events", "weatherstations"], record_limit=2
    )
    weather = _entity(hass, entry, "sensor", "weatherstations:matching")
    events = _entity(hass, entry, "sensor", "events:matching")
    alerts = _entity(hass, entry, "sensor", "alerts:matching")
    button = _entity(hass, entry, "button", "refresh")
    devices = dr.async_get(hass)
    assert devices.async_get(events.device_id).via_device_id == button.device_id
    devices.async_update_device(weather.device_id, name_by_user="My weather station")
    hass.config_entries.async_update_entry(entry, options={**entry.options, "sources": ["alerts"]})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert devices.async_get(events.device_id) is None
    customized = devices.async_get(weather.device_id)
    assert customized.name_by_user == "My weather station"
    assert entities.can_remove_source_device(hass, entry, customized)
    assert not entities.can_remove_source_device(hass, entry, devices.async_get(alerts.device_id))
    assert not entities.can_remove_source_device(hass, entry, devices.async_get(button.device_id))


@pytest.mark.parametrize(
    ("domain", "settings"),
    [
        (None, {}),
        ("sensor", {"display_precision": 0}),
        ("sensor", {"unit_of_measurement": UnitOfTemperature.CELSIUS}),
        ("sensor.private", {"other_setting": True}),
    ],
    ids=["defaults", "precision", "unit", "unknown-setting"],
)
async def test_retired_station_cleanup_preserves_sensor_options(hass, udot_api, domain, settings) -> None:
    """Remove a retired weather feed only when all its sensor settings are automatic."""
    entry = await _add_scope(hass, "Canyon weather", ["events", "weatherstations"], record_limit=1)
    registry = er.async_get(hass)
    temperature = _entity(hass, entry, "sensor", "weatherstations:505:air_temperature")
    assert "suggested_unit_of_measurement" in temperature.options["sensor.private"]
    assert "suggested_display_precision" in temperature.options["sensor"]
    if domain is not None:
        registry.async_update_entity_options(
            temperature.entity_id, domain, {**temperature.options[domain], **settings}
        )

    hass.config_entries.async_update_entry(entry, options={**entry.options, "sources": ["events"]})
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)

    device = dr.async_get(hass).async_get(temperature.device_id)
    current = registry.async_get(temperature.entity_id)
    if domain is None:
        assert device is None and current is None
    else:
        assert device is not None and current.id == temperature.id
        assert settings.items() <= current.options[domain].items()


async def test_phase_and_calendar_advance_without_feed_poll(hass, udot_api, monkeypatch) -> None:
    """Update report phase and calendar state at a published boundary without polling UDOT."""
    reports, requests, _ = udot_api
    now = datetime.now(UTC).replace(microsecond=0)
    start = now + timedelta(hours=1)
    end = start + timedelta(hours=1)
    reports["events"][1].update(StartDate=int(start.timestamp()), PlannedEndDate=int(end.timestamp()))
    deadlines = {}
    clock = now

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock

    def remember_deadline(_hass, callback, deadline):
        key = callback.__self__.unique_id
        deadlines[key] = (callback, deadline)
        return lambda: deadlines.pop(key, None)

    monkeypatch.setattr(entities, "datetime", FixedDateTime)
    monkeypatch.setattr(entities, "async_track_point_in_utc_time", remember_deadline)
    monkeypatch.setattr(sensor, "datetime", FixedDateTime)
    entry = await _add_scope(hass, "Upcoming schedule", ["events"], record_limit=2)
    report = _entity(hass, entry, "sensor", "events:102:report")
    calendar = _entity(hass, entry, "calendar", "events:published_windows")
    request_count = len(requests)
    assert hass.states.get(report.entity_id).attributes["published_window_phase"] == "scheduled"
    assert deadlines[calendar.unique_id][1] == start

    clock = start
    callback, deadline = deadlines.pop(report.unique_id)
    assert deadline == start
    callback(start)
    assert hass.states.get(report.entity_id).attributes["published_window_phase"] == "within_published_window"
    assert deadlines[report.unique_id][1] == end
    assert len(requests) == request_count


@pytest.mark.parametrize(
    ("choice", "first_unit", "first_distance", "second_unit", "second_distance"),
    [
        ("imperial", "mi", 1.4, "mi", 1.4),
        ("metric", "km", 2.2, "km", 2.2),
        ("home_assistant", "km", 2.2, "mi", 1.4),
    ],
)
async def test_map_distance_follows_scope_units_and_home_location(
    hass, udot_api, choice, first_unit, first_distance, second_unit, second_distance
) -> None:
    """Update the marker when the HA unit system or home position changes."""
    entry = await _add_scope(hass, "Map units", ["events"], record_limit=2, unit_system=choice)
    marker = _entity(hass, entry, "geo_location", "events:102:map")
    metric = hass.states.get(marker.entity_id)
    assert metric.attributes["unit_of_measurement"] == first_unit
    assert float(metric.state) == pytest.approx(first_distance)
    hass.config.units = US_CUSTOMARY_SYSTEM
    hass.bus.async_fire(EVENT_CORE_CONFIG_UPDATE)
    await hass.async_block_till_done()
    customary = hass.states.get(marker.entity_id)
    assert customary.attributes["unit_of_measurement"] == second_unit
    assert float(customary.state) == pytest.approx(second_distance)
    hass.config.latitude = 40.77
    hass.bus.async_fire(EVENT_CORE_CONFIG_UPDATE)
    await hass.async_block_till_done()
    assert float(hass.states.get(marker.entity_id).state) == 0


def test_line_only_marker_uses_distance_midpoint() -> None:
    """Place the marker halfway along the line instead of at its middle vertex."""
    report = TrafficRecord(
        "events",
        "10",
        "Uneven road line",
        None,
        None,
        "I-80",
        None,
        (((-112, 40), (-111.99, 40), (-111.9, 40)),),
        {},
    )
    assert _marker_position(report) == pytest.approx((40, -111.95))
