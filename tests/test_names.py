# Copyright 2026 - Foobucket

"""Check the names and identities users see through Home Assistant's registries."""

from __future__ import annotations

import json
from pathlib import Path

from homeassistant.const import STATE_UNKNOWN
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.json import json_bytes
from test_entity_lifecycle import _refresh
from test_home_assistant import _add_scope, _entity, hass, udot_api

from custom_components.udot_utah.calendar import _calendar_event
from custom_components.udot_utah.definitions import DOMAIN, FEEDS
from custom_components.udot_utah.entities import FeedEntity
from custom_components.udot_utah.inventory import entity_count
from custom_components.udot_utah.names import record_label, selected_labels
from custom_components.udot_utah.records import normalize_records
from custom_components.udot_utah.reports import get_report_windows, public_readings

__all__ = ["hass", "udot_api"]


async def test_every_feed_and_entity_has_a_readable_name(hass, udot_api):
    """Exercise all platforms, including disabled-by-default readings, in a real entry."""
    reports, _, _ = udot_api
    reports["events"][0].update(DirectionOfTravel="Northbound", Location="Exit 10")
    reports["weatherstations"][0].update(
        StationName="Canyon summit",
        SurfaceTemp=30,
        RelativeHumidity=87,
        WindSpeedGust=18,
        DewpointTemp=28,
        SubSurfaceTemp=33,
        WindDirection="N",
    )
    reports.update(
        alerts=[{"Id": 1, "Message": "Canyon travel advisory"}],
        roadconditions=[{"Id": 2, "RoadwayName": "I-80", "RoadCondition": "Dry"}],
        forecast=[{"Id": 3, "Roadway": "I-80", "ForecastInfo": [{"Condition": "Wet"}]}],
        restareas=[{"Id": 4, "Name": "Valley stop", "Location": "I-15", "CarStalls": 20, "TruckStalls": 4}],
        snowplows=[{"Id": 5, "Name": "ABC12345678901234"}],
        mountainpasses=[
            {
                "Id": 6,
                "Name": "Parleys Summit",
                "Roadway": "I-80",
                "SurfaceStatus": "Dry",
                "MaxElevation": 7100,
                "WindDirection": "W",
                "WindGust": 25,
                "WindSpeed": 10,
                "RelativeHumidity": 75,
                "Precipitation": "Yes",
                "SnowfallRate": "Light",
                "AirTemperature": 30,
                "SurfaceTemp": 31,
                "Visibility": 2,
            }
        ],
        messagesigns=[
            {
                "Id": 7,
                "Roadway": "I-15 NB",
                "DirectionOfTravel": "Northbound",
                "Name": "I-15 NB at Exit 12",
                "Messages": ["Slow down"],
            }
        ],
    )
    entry = await _add_scope(hass, "Commute", list(FEEDS), record_limit=2)
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    entities = er.async_entries_for_config_entry(registry, entry.entry_id)
    for source, feed in entry.runtime_data.data.items():
        predicted = entity_count(
            entry.runtime_data.scope, source, feed.selected, entry.options["trip_summaries"]
        )
        assert predicted == sum(i.unique_id.startswith(f"{entry.entry_id}:{source}:") for i in entities)
    strings = json.loads(
        (Path(__file__).parents[1] / "custom_components" / DOMAIN / "translations/en.json").read_text(
            encoding="utf-8"
        )
    )
    # This fixture exercises every name template, including map and camera views.
    assert {(item.domain, item.translation_key) for item in entities} == {
        (domain, key) for domain, translations in strings["entity"].items() for key in translations
    }
    assert strings["selector"]["source"]["options"] == {k: feed.name for k, feed in FEEDS.items()}
    for item in entities:
        assert item.original_name and "{" not in item.original_name
        assert len(item.original_name) < 200
        assert item.original_name == " ".join(item.original_name.split())
        device = devices.async_get(item.device_id)
        if item.domain == "button":
            assert device.name == "Commute"
            continue
        source = item.unique_id.split(":", 2)[1]
        assert device.name == f"Commute · {FEEDS[source].name}"
        if item.disabled_by is None:
            state = hass.states.get(item.entity_id)
            assert state.name == f"{device.name} {item.original_name}"

    for domain, suffix, expected in (
        ("sensor", "events:matching", "Matching events"),
        ("sensor", "cameras:matching", "Matching cameras"),
        ("binary_sensor", "events:is_full_closure", "Full closure reported"),
        ("binary_sensor", "events:101:closure", "I-15 NB · Exit 10 · Full closure"),
        ("geo_location", "events:101:map", "I-15 NB · Exit 10 · Map location"),
        ("sensor", "events:101:report", "I-15 NB · Exit 10 · Event details"),
        ("sensor", "weatherstations:505:wind_speed_avg", "Canyon summit · Average wind speed"),
        ("sensor", "mountainpasses:6:max_elevation", "I-80 · Parleys Summit · Maximum elevation"),
        ("sensor", "roadconditions:2:report", "I-80 · Segment 2 · Road conditions"),
        ("sensor", "forecast:3:report", "I-80 · Segment 3 · Road forecast"),
        ("sensor", "snowplows:5:report", "Plow 5 · Travel direction"),
        ("sensor", "messagesigns:7:report", "I-15 NB at Exit 12 · Sign message"),
        ("sensor", "restareas:4:truck_stalls", "Valley stop · Truck parking capacity"),
        ("camera", "cameras:303:view:404", "Synthetic I-15 camera · North view"),
    ):
        assert _entity(hass, entry, domain, suffix).original_name == expected
    plow = _entity(hass, entry, "sensor", "snowplows:5:report")
    assert hass.states.get(plow.entity_id).state == STATE_UNKNOWN


async def test_duplicate_names_refresh_without_renaming_entities(hass, udot_api):
    """Add IDs only when needed. Keep user changes and prune expired automatic reports."""
    reports, _, _ = udot_api
    reports["events"][0]["Description"] = "Ramp work"
    reports["events"][1]["Description"] = "Ramp work"
    entry = await _add_scope(hass, "Traffic events", ["events"], record_limit=2)
    registry = er.async_get(hass)
    first = _entity(hass, entry, "sensor", "events:101:report")
    second = _entity(hass, entry, "sensor", "events:102:report")
    assert dr.async_get(hass).async_get(first.device_id).name == "Traffic events feed"
    assert first.original_name == "I-15 · Ramp work (#101) · Event details"
    assert second.original_name == "I-15 · Ramp work (#102) · Event details"
    registry.async_update_entity(second.entity_id, name="My exit", new_entity_id="sensor.my_exit")

    reports["events"][1]["Description"] = "Bridge repairs"
    await _refresh(hass, entry)
    assert registry.async_get(first.entity_id).original_name == "I-15 · Ramp work · Event details"
    assert registry.async_get("sensor.my_exit").original_name == "I-15 · Bridge repairs · Event details"
    assert registry.async_get("sensor.my_exit").name == "My exit"
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert registry.async_get(first.entity_id).object_id_base == first.object_id_base
    reports["events"].clear()
    await _refresh(hass, entry)
    assert registry.async_get(first.entity_id) is None
    assert registry.async_get("sensor.my_exit").name == "My exit"


def test_duplicate_camera_views_and_long_titles():
    """Keep the view identifiable even when camera groups reuse the same IDs."""
    cameras = normalize_records(
        "cameras",
        [
            {
                "Id": n,
                "Location": "Exit 10",
                "Views": [{"Id": 1, "Description": "Looking north"}, {"Id": 2, "Description": "Exit 10"}],
            }
            for n in (12, 13)
        ],
    )
    labels = selected_labels(cameras)
    assert len(set(labels.values())) == len(labels)
    assert labels["12", "1"] == "Exit 10 · Looking north (#12/1)"
    assert labels["13", "2"] == "Exit 10 · View 2 (#13/2)"
    reports = normalize_records(
        "events", [{"Id": "event" * 12 + n, "Description": "Road work " * 45} for n in ("1", "2")]
    )
    assert len(set(selected_labels(reports).values())) == 2
    assert all(len(record_label(report)) <= 80 for report in reports)
    assert record_label(normalize_records("snowplows", [{"Id": 1, "Name": "Unit 7"}])[0]) == "Unit 7"
    assert record_label(normalize_records("messagesigns", [{"Id": 0}])[0]) == "Sign 0"
    report = normalize_records("events", [{"Id": 1, "RoadwayName": "I-15 NB", "Name": "I-15"}])[0]
    assert record_label(report) == "I-15 NB"
    events = normalize_records(
        "events",
        [
            {"Id": 1, "RoadwayName": "I-15", "Location": "I-15 at Exit 9", "DirectionOfTravel": "N"},
            {"Id": 2, "RoadwayName": "SR-15", "Location": "SR-150 junction"},
            {
                "Id": 3,
                "RoadwayName": "I-15",
                "Location": "I-15 NB at Exit 8",
                "DirectionOfTravel": "Northbound",
            },
        ],
    )
    assert list(map(record_label, events)) == [
        "I-15 NB at Exit 9",
        "SR-15 · SR-150 junction",
        "I-15 NB at Exit 8",
    ]


async def test_previous_count_id_survives_new_translation(hass, udot_api, monkeypatch):
    """Simulate a count registered using the name shared by older releases."""
    with monkeypatch.context() as legacy:
        legacy.setattr(FeedEntity, "suggested_object_id", property(lambda self: "Matching records"))
        entry = await _add_scope(hass, "Morning", ["events"], record_limit=1)
    count = _entity(hass, entry, "sensor", "events:matching")
    assert count.entity_id.endswith("_matching_records")
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    updated = _entity(hass, entry, "sensor", "events:matching")
    assert updated.entity_id == count.entity_id
    assert updated.object_id_base == count.object_id_base
    assert updated.original_name == "Matching events"


async def test_names_states_and_calendar_redact_query_values(hass, udot_api):
    """Protect display paths as well as action responses, keeping full-width IDs exact."""
    reports, _, _ = udot_api
    url = "https://example.org/notice?key=private-placeholder"
    reports["events"][1].update(Description=f"Roadwork\n  <br> {url}", RoadwayName=url, DirectionOfTravel=url)
    entry = await _add_scope(hass, "Privacy", ["events"], record_limit=2)
    entity = _entity(hass, entry, "sensor", "events:102:report")
    state = hass.states.get(entity.entity_id)
    assert "private-placeholder" not in str(state.attributes)
    assert "private-placeholder" not in state.state
    assert "<br>" not in state.name and "\n" not in state.name
    record = entry.runtime_data.get_feed("events").selected_by_id["102"]
    event = _calendar_event(record, get_report_windows(record)[0])
    assert "private-placeholder" not in str((event.uid, event.location, event.summary, event.description))
    value = 10**25
    report = normalize_records("events", [{"Id": value, "Extra": [-value]}])[0]
    readings, _ = public_readings(report, metric=False)
    assert json.loads(json_bytes(readings)) == {"id": str(value), "extra": [str(-value)]}
