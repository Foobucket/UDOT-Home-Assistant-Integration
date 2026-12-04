# Copyright 2026 - Foobucket
"""Exercise response action permissions, template inputs and bounded outputs."""

from dataclasses import replace
from json import dumps
from unittest.mock import Mock

import probatio
import pytest
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_READ_ONLY
from homeassistant.auth.permissions.const import POLICY_READ
from homeassistant.core import Context
from homeassistant.exceptions import Unauthorized, UnknownUser
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.script import Script
from test_home_assistant import _add_scope, _entity
from test_home_assistant import hass as hass  # noqa: PLC0414
from test_home_assistant import udot_api as udot_api  # noqa: PLC0414

from custom_components.udot_utah import actions
from custom_components.udot_utah.coordinator import ScopeFeed
from custom_components.udot_utah.definitions import DOMAIN
from custom_components.udot_utah.gateway import FeedSnapshot
from custom_components.udot_utah.records import normalize_records


def _feed(records):
    """Publish complete matches while leaving the entity selection empty."""
    return ScopeFeed(FeedSnapshot(records, True), records, (), {})


async def test_response_actions_require_admin_for_user_calls(hass, udot_api):
    """An account that can see the summary still cannot read its uncapped details."""
    entry = await _add_scope(hass, "Traffic desk", ["events", "weatherstations"], record_limit=1)
    await hass.auth.async_create_user("Test owner")
    viewer = await hass.auth.async_create_user("Dashboard viewer", group_ids=[GROUP_ID_READ_ONLY])
    administrator = await hass.auth.async_create_user("Traffic admin", group_ids=[GROUP_ID_ADMIN])
    matching = _entity(hass, entry, "sensor", "events:matching")
    assert viewer.permissions.check_entity(matching.entity_id, POLICY_READ)
    assert not viewer.is_admin
    assert administrator.is_admin and not administrator.is_owner
    scope = {"config_entry_id": entry.entry_id}
    for action, data, response_key in (
        ("get_report", {"source": "events", "record_id": 102}, "record"),
        ("get_briefing", {"sources": ["events", "weatherstations"]}, "sources"),
        ("get_geojson", {"sources": ["events", "weatherstations"]}, "features"),
    ):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(
                DOMAIN,
                action,
                {**scope, **data},
                blocking=True,
                return_response=True,
                context=Context(user_id=viewer.id),
            )
        with pytest.raises(UnknownUser):
            await hass.services.async_call(
                DOMAIN,
                action,
                {**scope, **data},
                blocking=True,
                return_response=True,
                context=Context(user_id="unknown-user"),
            )

        response = await hass.services.async_call(
            DOMAIN,
            action,
            {**scope, **data},
            blocking=True,
            return_response=True,
            context=Context(user_id=administrator.id),
        )
        assert response[response_key]


async def test_report_action_resolves_numeric_change_id_in_system_script(hass, udot_api):
    """The Home Assistant script engine turns the templated provider ID into an integer."""
    entry = await _add_scope(hass, "Script traffic scope", ["events"], record_limit=1)
    step = {
        "action": f"{DOMAIN}.get_report",
        "data": {
            "config_entry_id": entry.entry_id,
            "source": "events",
            "record_id": "{{ trigger.event.data.record_id }}",
        },
        "response_variable": "report",
    }
    script = Script(hass, cv.SCRIPT_SCHEMA([step]), "Traffic change", "automation")
    result = await script.async_run({"trigger": {"event": {"data": {"record_id": "102"}}}})
    assert result is not None
    assert result.variables["report"]["record_id"] == "102"
    assert result.variables["report"]["record"]["id"] == "102"

    lookup = {"config_entry_id": entry.entry_id, "source": "events"}
    for invalid_id in (True, 102.0, " ", [], "x" * 513):
        with pytest.raises(probatio.Invalid):
            await hass.services.async_call(
                DOMAIN, "get_report", {**lookup, "record_id": invalid_id}, blocking=True, return_response=True
            )


def test_briefing_fills_sources_in_turn_before_byte_budget_is_exhausted(monkeypatch):
    """Every ready source gets a turn, and exhausted budgets stop detail serialization."""
    reports = normalize_records("events", [{"ID": i, "Name": "Incident"} for i in range(20)])
    cameras = normalize_records("cameras", [{"Id": 100, "Location": "Canyon"}])
    detail = Mock(wraps=actions._detail)
    monkeypatch.setattr(actions, "_detail", detail)
    monkeypatch.setattr(actions, "_size", lambda _item: 100)
    monkeypatch.setattr(actions, "_RESPONSE_BYTES", 220)
    response = actions.get_briefing({"events": _feed(reports), "cameras": _feed(cameras)}, limit=20)
    assert [record["id"] for record in response["sources"]["events"]["records"]] == ["0"]
    assert [record["id"] for record in response["sources"]["cameras"]["records"]] == ["100"]
    assert response["sources"]["events"]["omitted_records"] == 19
    assert response["sources"]["events"]["matching_records"] == 20
    assert detail.call_count == 2


def test_geojson_feature_limit_shares_sources_and_counts_without_serializing(monkeypatch):
    """A feature cap leaves room for later sources and skips rendering all leftovers."""
    events = normalize_records(
        "events", [{"ID": i, "Name": "Incident", "Latitude": 40.7, "Longitude": -111.9} for i in range(100)]
    )
    cameras = normalize_records("cameras", [{"Id": 100, "Latitude": 40.5, "Longitude": -111.8}])
    size = Mock(wraps=actions._size)
    monkeypatch.setattr(actions, "_size", size)
    response = actions.get_geojson({"events": _feed(events), "cameras": _feed(cameras)}, limit=2)
    assert [feature["id"] for feature in response["features"]] == ["events:0", "cameras:100"]
    assert response["omitted"] == 99
    assert size.call_count == 2


def test_geojson_separates_plow_fixes_trails_and_detours_from_road_geometry():
    """A reported fix stays a point, with optional complete supplemental lines."""
    road = ((-111.9, 40.7), (-111.8, 40.7))
    detour = ((-111.9, 40.8), (-111.8, 40.8))
    trail = ((-111.7, 40.6), (-111.6, 40.5))
    (event,) = normalize_records("events", [{"ID": 5, "Name": "Scheduled road work"}])
    event = replace(
        event, geometry=(road,), attributes={"detour_geometry": (detour,), "detour_polyline": "x"}
    )
    plow, no_fix = normalize_records(
        "snowplows", [{"ID": 6, "Latitude": 40.7, "Longitude": -111.9}, {"ID": 7}]
    )
    plow = replace(plow, geometry=(trail,))
    no_fix = replace(no_fix, geometry=(trail,))
    data = {"events": _feed((event,)), "snowplows": _feed((plow, no_fix))}
    default = actions.get_geojson(data, limit=5)
    assert [feature["id"] for feature in default["features"]] == ["events:5", "snowplows:6"]
    assert default["features"][1]["geometry"] == {"type": "Point", "coordinates": [-111.9, 40.7]}
    assert default["features"][1]["properties"]["geometry_role"] == "reported_position"

    complete = actions.get_geojson(data, limit=5, include_plow_trails=True, include_detours=True)
    assert complete["features"][:2] == default["features"]
    assert [feature["id"] for feature in complete["features"][2:]] == [
        "reported_detour:events:5",
        "reported_trail:snowplows:6",
        "reported_trail:snowplows:7",
    ]
    assert complete["features"][2]["geometry"] == {
        "type": "LineString",
        "coordinates": list(map(list, detour)),
    }
    assert complete["features"][3]["geometry"] == {
        "type": "LineString",
        "coordinates": list(map(list, trail)),
    }
    capped = actions.get_geojson(data, limit=2, include_plow_trails=True, include_detours=True)
    assert capped["features"] == default["features"]
    assert capped["omitted"] == 3
    assert actions.get_report(data, source="events", record_id="5")["record"]["attributes"] == {}


def test_briefing_byte_ceiling_includes_full_response_wrapper():
    """Large text exhausts the serialization budget without starving a second feed."""
    events = normalize_records(
        "events", [{"ID": i, "Name": "Road work", "Description": "東" * 2048} for i in range(100)]
    )
    cameras = normalize_records("cameras", [{"Id": 100, "Location": "Canyon"}])
    response = actions.get_briefing({"events": _feed(events), "cameras": _feed(cameras)}, limit=100)
    assert response["sources"]["cameras"]["records"]
    assert response["sources"]["events"]["omitted_records"] > 0
    assert len(dumps(response, ensure_ascii=True).encode()) < 1024 * 1024
