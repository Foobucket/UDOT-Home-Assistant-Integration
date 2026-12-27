# Copyright 2026 - Foobucket
"""Load native editors and check that configured automations only see their own trip."""

from unittest.mock import Mock

import probatio
import pytest
from homeassistant.helpers.condition import ConditionConfig
from homeassistant.helpers.selector import selector
from homeassistant.helpers.trigger import TriggerConfig
from homeassistant.util.yaml import load_yaml_dict
from test_home_assistant import _add_scope, hass, udot_api

from custom_components.udot_utah import condition, trigger
from custom_components.udot_utah.changes import TRAFFIC_CHANGE
from tools.reference import COMPONENT

__all__ = ["hass", "udot_api"]


async def test_native_triggers(hass):
    """Ignore other trips, extra fields and unrelated transitions, then detach cleanly."""
    types = await trigger.async_get_triggers(hass)
    descriptions = load_yaml_dict(COMPONENT / "triggers.yaml")
    assert types.keys() == descriptions.keys()
    for key, kind in (
        ("full_closure_reported", "closure_escalated"),
        ("feed_coverage_lost", "feed_failed"),
        ("published_window_started", "window_started"),
    ):
        assert selector(descriptions[key]["fields"]["config_entry_id"]["selector"])
        cls = types[key]
        with pytest.raises(probatio.Invalid):
            await cls.async_validate_config(hass, {"options": {}})
        cfg = await cls.async_validate_config(hass, {"options": {"config_entry_id": "one"}})
        instance = cls(hass, TriggerConfig(key="udot_utah." + key, **cfg))
        runner = Mock()
        unsubscribe = await instance.async_attach_runner(runner)
        for entry, change in (("two", kind), ("one", "other"), ("one", kind)):
            hass.bus.async_fire(
                TRAFFIC_CHANGE, {"config_entry_id": entry, "kind": change, "ignore": "sample"}
            )
        await hass.async_block_till_done()
        unsubscribe()
        hass.bus.async_fire(TRAFFIC_CHANGE, {"config_entry_id": "one", "kind": kind})
        await hass.async_block_till_done()
        assert runner.call_count == 1
        payload = runner.call_args.args[0]
        assert payload["kind"] == kind and "ignore" not in payload


async def test_overlapping_condition(hass, udot_api):
    """A closed report beyond the entity cap has a start one hour after setup."""
    entries = await condition.async_get_conditions(hass)
    descriptions = load_yaml_dict(COMPONENT / "conditions.yaml")
    assert entries.keys() == descriptions.keys()
    cls = entries["closure_overlaps_drive"]
    for field in descriptions["closure_overlaps_drive"]["fields"].values():
        assert selector(field["selector"])

    async def make(entry, **options):
        cfg = await cls.async_validate_config(hass, {"options": {"config_entry_id": entry, **options}})
        instance = cls(hass, ConditionConfig(**cfg))
        await instance.async_setup()
        return instance

    unknown = await make("gone")
    assert unknown.async_check() is False
    entry = await _add_scope(hass, "One", ["events"], record_limit=1)
    now = await make(entry.entry_id)
    later = await make(entry.entry_id, leave_in=70)
    drive = await make(entry.entry_id, duration_minutes=90)
    after = await make(entry.entry_id, leave_in=150)
    assert not now.async_check() and later.async_check() and drive.async_check()
    assert not after.async_check()
    entry.runtime_data.last_update_success = False
    assert drive.async_check() is False
    entry.runtime_data.last_update_success = True
    with pytest.raises(probatio.Invalid):
        await make(entry.entry_id, leave_in=-1)
