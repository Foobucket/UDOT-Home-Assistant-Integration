# Copyright 2026 - Foobucket
"""Exercise scope configuration and shared credentials through Home Assistant."""

from json import dumps, loads

import pytest
from homeassistant.config_entries import SOURCE_REAUTH, SOURCE_RECONFIGURE, ConfigEntryState
from homeassistant.core import DOMAIN as HOMEASSISTANT_DOMAIN
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from test_home_assistant import _add_scope
from test_home_assistant import hass as hass
from test_home_assistant import udot_api as udot_api

from custom_components.udot_utah.definitions import DOMAIN
from custom_components.udot_utah.diagnostics import async_get_config_entry_diagnostics
from custom_components.udot_utah.runtime import acquire_gateway


async def test_reauthentication_repairs_every_scope_sharing_the_key(hass, udot_api):
    """Renewing one scope clears both active Home Assistant reauthentication repairs."""
    first = await _add_scope(hass, "Morning route", ["events"], record_limit=1)
    second = await _add_scope(hass, "Return route", ["weatherstations"], record_limit=2)
    scopes = (first, second)
    original = first.runtime_data.lease.gateway
    old_key = first.data["api_key"]
    options = [dict(entry.options) for entry in scopes]
    assert second.runtime_data.lease.gateway is original

    for entry in scopes:
        entry.async_start_reauth(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    forms = [next(entry.async_get_active_flows(hass, {SOURCE_REAUTH})) for entry in scopes]
    registry = ir.async_get(hass)
    issue_ids = [f"config_entry_reauth_{DOMAIN}_{entry.entry_id}" for entry in scopes]
    assert all(registry.async_get_issue(HOMEASSISTANT_DOMAIN, issue_id) for issue_id in issue_ids)

    first_flow = forms[0]["flow_id"]
    result = await hass.config_entries.flow.async_configure(first_flow, {"api_key": "invalid key"})
    assert result["step_id"] == "reauth_confirm"
    assert "invalid_auth" in result["errors"].values()
    assert all(entry.data["api_key"] == old_key for entry in scopes)

    replacement = "synthetic-repaired-key"
    result = await hass.config_entries.flow.async_configure(first_flow, {"api_key": replacement})
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done(wait_background_tasks=True)

    assert [dict(entry.options) for entry in scopes] == options
    assert all(entry.data["api_key"] == replacement for entry in scopes)
    assert all(entry.state is ConfigEntryState.LOADED for entry in scopes)
    assert first.runtime_data.lease.gateway is not original
    assert first.runtime_data.lease.gateway is second.runtime_data.lease.gateway
    assert not any(list(entry.async_get_active_flows(hass, {SOURCE_REAUTH})) for entry in scopes)
    assert all(registry.async_get_issue(HOMEASSISTANT_DOMAIN, issue_id) is None for issue_id in issue_ids)


@pytest.mark.parametrize("update_shared", [False, True], ids=["one-scope", "all-shared-scopes"])
async def test_reconfigure_requires_explicit_consent_to_rotate_shared_key(hass, udot_api, update_shared):
    """A voluntary key change defaults to one scope and can explicitly include its sibling."""
    first = await _add_scope(hass, "Town roads", ["events"], record_limit=1)
    second = await _add_scope(hass, "Canyon roads", ["weatherstations"], record_limit=1)
    old_key = second.data["api_key"]
    old_runtime = second.runtime_data
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": first.entry_id}
    )
    assert form["step_id"] == "reconfigure"
    assert form["description_placeholders"]["count"] == "2"

    replacement = "synthetic-voluntary-key"
    supplied = {"api_key": f" {replacement} "}
    if update_shared:
        supplied["update_shared"] = True
    result = await hass.config_entries.flow.async_configure(form["flow_id"], supplied)
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)

    assert first.state is second.state is ConfigEntryState.LOADED
    assert first.data["api_key"] == replacement
    if update_shared:
        assert second.data["api_key"] == replacement
        assert second.runtime_data is not old_runtime
        assert first.runtime_data.lease.gateway is second.runtime_data.lease.gateway
    else:
        assert second.data["api_key"] == old_key
        assert second.runtime_data is old_runtime
        assert first.runtime_data.lease.gateway is not second.runtime_data.lease.gateway


async def test_scope_defaults_invalid_corridor_and_clearing_existing_filters(hass, udot_api):
    """Validate geometry before saving and remove unused settings when the coverage changes."""
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    flow_id = form["flow_id"]
    form = await hass.config_entries.flow.async_configure(
        flow_id, {"api_key": "synthetic-corridor-key", "title": "Test corridor", "mode": "corridor"}
    )
    assert form["step_id"] == "scope"
    form = await hass.config_entries.flow.async_configure(flow_id, {"corridor": '{"type": "Point"}'})
    assert form["step_id"] == "scope"
    assert "invalid_corridor" in form["errors"].values()
    assert not hass.config_entries.async_entries(DOMAIN)

    line = [[-111.95, 40.75], [-111.85, 40.75]]
    route = {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": line},
        "properties": {"description": "Private route notes"},
    }
    result = await hass.config_entries.flow.async_configure(
        flow_id, {"corridor": dumps(route), "roads": "I-15", "direction": "eastbound"}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    entry = result["result"]
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    default_sources = ["events", "alerts", "roadconditions", "cameras"]
    assert entry.options["sources"] == default_sources
    assert entry.options["roads"] == "I-15"
    assert entry.options["direction"] == "eastbound"
    assert entry.options["buffer_mi"] == 1
    assert loads(entry.options["corridor"]) == {"type": "MultiLineString", "coordinates": [line]}

    form = await hass.config_entries.options.async_init(entry.entry_id)
    flow_id = form["flow_id"]
    form = await hass.config_entries.options.async_configure(flow_id, {"mode": "statewide"})
    assert form["step_id"] == "scope"
    result = await hass.config_entries.options.async_configure(
        flow_id, {"location": {"latitude": 40.6, "longitude": -112.1}}
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.scope.mode == "statewide"
    assert entry.options["sources"] == default_sources
    assert entry.options["latitude"] == 40.6
    assert entry.options["longitude"] == -112.1
    assert set(entry.options).isdisjoint({"corridor", "buffer_mi", "buffer_km", "roads", "direction"})


@pytest.mark.parametrize(
    ("mode", "legacy_key", "miles_key", "kilometers", "displayed_miles"),
    [
        ("radius", "radius_km", "radius_mi", 0.1, 0.062137),
        ("corridor", "buffer_km", "buffer_mi", 100, 62.137119),
    ],
)
async def test_legacy_scope_keeps_exact_coverage_until_edited(
    hass, udot_api, mode, legacy_key, miles_key, kilometers, displayed_miles
):
    """An unchanged options save preserves the old boundary and accepts new mile inputs."""
    entry = await _add_scope(hass, "Legacy roads", ["events"], record_limit=2)
    legacy = dict(entry.options)
    del legacy["radius_mi"]
    legacy.update(mode=mode)
    legacy[legacy_key] = kilometers
    if mode == "corridor":
        del legacy["latitude"], legacy["longitude"]
        legacy["corridor"] = dumps({"type": "LineString", "coordinates": [[-112, 40], [-111, 40]]})
    hass.config_entries.async_update_entry(entry, options=legacy)
    assert await hass.config_entries.async_reload(entry.entry_id)
    assert getattr(entry.runtime_data.scope, legacy_key) == kilometers
    diagnostic_settings = (await async_get_config_entry_diagnostics(hass, entry))["settings"]
    assert diagnostic_settings[miles_key] == displayed_miles
    assert legacy_key not in diagnostic_settings

    form = await hass.config_entries.options.async_init(entry.entry_id)
    flow_id = form["flow_id"]
    form = await hass.config_entries.options.async_configure(flow_id, {"mode": mode})
    assert form["data_schema"]({})[miles_key] == displayed_miles
    result = await hass.config_entries.options.async_configure(flow_id, {"record_limit": 3})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options[legacy_key] == kilometers
    assert miles_key not in entry.options
    assert getattr(entry.runtime_data.scope, legacy_key) == kilometers

    form = await hass.config_entries.options.async_init(entry.entry_id)
    flow_id = form["flow_id"]
    await hass.config_entries.options.async_configure(flow_id, {"mode": mode})
    result = await hass.config_entries.options.async_configure(flow_id, {miles_key: 12.5})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options[miles_key] == 12.5
    assert legacy_key not in entry.options
    assert getattr(entry.runtime_data.scope, legacy_key) == 12.5 * 1.609344


async def test_unloaded_scope_diagnostics_return_only_public_configuration(hass, udot_api):
    """Diagnostics remain available while unloaded and discard prior gateway health."""
    entry = await _add_scope(hass, "Private test location", ["events"], record_limit=2)
    loaded = await async_get_config_entry_diagnostics(hass, entry)
    assert loaded["is_scope_available"] is True
    assert loaded["sources"]["events"]["is_available"] is True
    assert "gateway" in loaded

    assert await hass.config_entries.async_unload(entry.entry_id)
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["entry_state"] == ConfigEntryState.NOT_LOADED.value
    assert result["is_scope_available"] is False
    assert result["sources"] == {}
    assert "gateway" not in result
    assert result["settings"]["sources"] == ["events"]
    assert result["settings"]["mode"] == "radius"
    assert result["settings"]["radius_mi"] == 15
    assert {"location", "latitude", "longitude", "roads", "corridor", "direction"}.isdisjoint(
        result["settings"]
    )
    serialized = dumps(result)
    assert entry.data["api_key"] not in serialized
    assert entry.title not in serialized


async def test_gateway_reuses_normalized_key_and_released_lease_cache(hass, udot_api):
    """Different scopes reuse one validated cache across whitespace and lease handoff."""
    _, requests, _ = udot_api
    first = acquire_gateway(hass, "  synthetic-shared-lease\n")
    second = acquire_gateway(hass, "synthetic-shared-lease")
    try:
        assert first.gateway is second.gateway
        await first.gateway.async_validate()
        first.release()
        first.release()
        await second.gateway.async_validate()
    finally:
        first.release()
        second.release()

    reacquired = acquire_gateway(hass, "synthetic-shared-lease")
    separate = acquire_gateway(hass, "synthetic-other-lease")
    try:
        assert reacquired.gateway is first.gateway
        assert separate.gateway is not first.gateway
        await reacquired.gateway.async_validate()
        assert requests == ["alerts"]
        await separate.gateway.async_validate()
        assert requests == ["alerts", "alerts"]
    finally:
        reacquired.release()
        separate.release()
