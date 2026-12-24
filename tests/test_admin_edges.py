# Copyright 2026 - Foobucket

"""Exercise administrator changes that must leave unrelated state intact."""

from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigEntryDisabler, ConfigEntryState
from homeassistant.helpers import entity_registry as er
from test_home_assistant import _add_scope, _entity, hass, udot_api

from custom_components.udot_utah import config_flow, diagnostics, studio
from custom_components.udot_utah.definitions import DOMAIN

__all__ = ["hass", "udot_api"]


async def test_unknown_legacy_coverage_is_private(hass, udot_api):
    """An obsolete mode cannot leak a label or invent a location in the repair form."""
    entry = await _add_scope(hass, "Legacy", ["events"], record_limit=2)
    legacy = {"mode": "obsolete private mode", "record_limit": "secret setting", "sources": ["events"]}
    hass.config_entries.async_update_entry(entry, options=legacy)
    settings = (await diagnostics.async_get_config_entry_diagnostics(hass, entry))["settings"]
    assert "mode" not in settings and "record_limit" not in settings
    assert settings["sources"] == ["events"]
    form = config_flow._scope_schema(hass, legacy["mode"], legacy, False)
    assert not set(form.schema).intersection({"location", "corridor", "radius_mi", "buffer_mi"})


async def test_invalid_options_preserve_saved_trip(hass, udot_api):
    """A form with no feeds must keep the current entry active for correction."""
    entry = await _add_scope(hass, "Correctable", ["events"], record_limit=2)
    flow = hass.config_entries.options
    ident = (await flow.async_init(entry.entry_id))["flow_id"]
    await flow.async_configure(ident, {"mode": "statewide"})
    result = await flow.async_configure(ident, {"sources": []})
    assert result["step_id"] == "scope" and result["errors"] == {"base": "missing_feeds"}
    assert entry.options["mode"] == "radius" and entry.options["sources"] == ["events"]
    flow.async_abort(ident)


async def test_shared_rotation_preserves_disabled_trip(hass, udot_api):
    """Updating all credentials neither enables nor reloads a disabled sibling."""
    live = await _add_scope(hass, "Daily", ["events"], record_limit=2)
    paused = await _add_scope(hass, "Seasonal", ["events"], record_limit=1)
    entries = hass.config_entries
    await entries.async_set_disabled_by(paused.entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done(wait_background_tasks=True)
    form = await entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": live.entry_id}
    )
    key = "synthetic-seasonal-key"
    result = await entries.flow.async_configure(form["flow_id"], {"api_key": key, "update_shared": True})
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert live.data["api_key"] == paused.data["api_key"] == key
    assert live.state is ConfigEntryState.LOADED
    assert paused.disabled_by is ConfigEntryDisabler.USER
    assert paused.state is ConfigEntryState.NOT_LOADED


async def test_identical_draft_keeps_loaded_coordinator(hass, udot_api):
    """Re-saving the same trip must leave the active coordinator and revision intact."""
    entry = await _add_scope(hass, "Unchanged", ["events"], record_limit=2)
    before = entry.runtime_data
    revision = entry.modified_at.isoformat()
    result = await studio.execute(
        hass,
        {
            "type": "udot_utah/apply",
            "entry_id": entry.entry_id,
            "revision": revision,
            "options": dict(entry.options),
        },
    )
    await hass.async_block_till_done(wait_background_tasks=True)
    assert result == {"revision": revision}
    assert entry.runtime_data is before


async def test_preserve_explicit_closure_exposure(hass, udot_api):
    """An administrator's decision to expose a closure outlives report retirement."""
    reports, _, _ = udot_api
    entry = await _add_scope(hass, "Custom exposure", ["events"], record_limit=2)
    closure = _entity(hass, entry, "binary_sensor", "events:102:closure")
    registry = er.async_get(hass)
    registry.async_update_entity_options(closure.entity_id, "conversation", {"should_expose": True})
    reports["events"] = []
    await entry.runtime_data.async_force_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    retained = registry.async_get(closure.entity_id)
    assert retained is not None and retained.options["conversation"]["should_expose"] is True
