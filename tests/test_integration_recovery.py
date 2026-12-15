# Copyright 2026 - Foobucket
"""Exercise recovery after saved settings, provider health, or discovery work changes."""

from asyncio import Event, create_task, wait_for
from json import dumps, loads
from unittest.mock import AsyncMock

import pytest
from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigEntryState
from homeassistant.const import EVENT_STATE_CHANGED, STATE_UNAVAILABLE
from homeassistant.core import callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import EntityPlatform
from test_home_assistant import _add_scope, _entity, hass, udot_api

from custom_components import udot_utah
from custom_components.udot_utah import config_flow, entities, gateway
from custom_components.udot_utah.definitions import DOMAIN
from custom_components.udot_utah.diagnostics import async_get_config_entry_diagnostics
from custom_components.udot_utah.scope import MAX_CORRIDOR_TEXT

__all__ = ["hass", "udot_api"]


async def test_legacy_statewide_entry_ranks_from_home(hass, udot_api):
    """Load a historic statewide entry with no ranking center or distance restriction."""
    entry = await _add_scope(hass, "Roads statewide", ["events"], record_limit=1)
    legacy = {"mode": "statewide", "sources": ["events"], "record_limit": 1}
    hass.config_entries.async_update_entry(entry, options=legacy)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    scope = entry.runtime_data.scope
    assert (scope.latitude, scope.longitude) == (hass.config.latitude, hass.config.longitude)
    assert len(entry.runtime_data.get_feed("events").matches) == 2
    assert entry.options == legacy


@pytest.mark.parametrize(("invalid", "error"), [("sources", "invalid_scope"), ("api_key", "invalid_auth")])
async def test_broken_stored_entry_refuses_setup(hass, udot_api, invalid, error):
    """Invalid persisted options and absent credentials surface actionable setup errors."""
    entry = await _add_scope(hass, "Recovery", ["events"], record_limit=1)
    assert await hass.config_entries.async_unload(entry.entry_id)
    if invalid == "sources":
        hass.config_entries.async_update_entry(entry, options={**entry.options, "sources": ["retired-feed"]})
    else:
        hass.config_entries.async_update_entry(entry, data={})
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert entry.error_reason_translation_key == error


async def test_broken_saved_distance_can_be_repaired_in_options(hass, udot_api):
    """Redact corrupt distances from diagnostics and offer an editable default."""
    entry = await _add_scope(hass, "Repair a radius", ["events"], record_limit=1)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "radius_mi": "bad"})
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    assert "radius_mi" not in diagnostics["settings"]
    form = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(form["flow_id"], {"mode": "radius"})
    assert form["data_schema"]({})["radius_mi"] == 30
    result = await hass.config_entries.options.async_configure(form["flow_id"], {"radius_mi": 8})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options["radius_mi"] == 8


async def test_legacy_geojson_object_opens_in_route_editor(hass, udot_api):
    """The text editor accepts a route previously persisted as a JSON object."""
    entry = await _add_scope(hass, "Historic corridor", ["events"], record_limit=1)
    line = {"type": "LineString", "coordinates": [[-111.9, 40.7], [-111.9, 40.8]]}
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "mode": "corridor", "corridor": line}
    )
    form = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(form["flow_id"], {"mode": "corridor"})
    assert loads(form["data_schema"]({})["corridor"]) == line


@pytest.mark.parametrize(
    ("fields", "reason"),
    [
        ({"location": "bad"}, "invalid_scope"),
        ({"sources": []}, "missing_feeds"),
        ({"location": {"latitude": 91, "longitude": 0}}, "invalid_scope"),
    ],
)
def test_scope_settings_explain_invalid_submissions(fields, reason):
    """The config-entry builder checks field types, feed selection and coordinate limits."""
    options = {"location": {"latitude": 40, "longitude": -111}, "sources": ["events"], "radius_mi": 1}
    _, error = config_flow._settings("radius", {**options, **fields}, "imperial", False)
    assert error == reason


def test_scope_settings_reject_corridor_that_would_fail_on_reload():
    """A compact route can grow when the saved geometry is converted to a MultiLineString."""
    points = [[-111.12345678901234, 40.12345678901234]] * 4999
    line = dumps({"type": "LineString", "coordinates": points}, separators=(",", ":"))
    assert len(line) <= MAX_CORRIDOR_TEXT
    options = {"corridor": line, "sources": ["events"], "buffer_mi": 1}
    _, error = config_flow._settings("corridor", options, "imperial", False)
    assert error == "corridor_too_large"


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (gateway.AuthError("unpublished provider detail"), "invalid_auth"),
        (gateway.FeedError("unpublished provider detail"), "cannot_connect"),
        (RuntimeError("unpublished provider detail"), "unknown"),
    ],
)
async def test_credential_errors_keep_the_setup_form_private(hass, udot_api, caplog, failure, reason):
    """Offer the matching retry form and keep credentials and remote error text private."""
    reports, _, _ = udot_api
    reports["alerts"] = failure
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    form = await hass.config_entries.flow.async_configure(form["flow_id"], {"api_key": "test-form-key"})
    assert form["step_id"] == "user" and form["errors"] == {"base": reason}
    assert "unpublished provider detail" not in caplog.text and "test-form-key" not in caplog.text
    assert hass.config_entries.async_entries(DOMAIN) == []


async def test_unsupported_unit_cannot_reach_credential_check(hass, udot_api):
    """Validate the settings even when a caller invokes the flow step without its selector."""
    _, requests, _ = udot_api
    flow = config_flow.UdotConfigFlow()
    flow.hass = hass
    result = await flow.async_step_user({"api_key": "synthetic", "unit_system": "unknown"})
    assert result["errors"] == {"base": "invalid_scope"}
    assert requests == []


@pytest.mark.parametrize("during_validation", [False, True], ids=["open-form", "validation-in-progress"])
async def test_concurrent_reconfigure_preserves_the_newer_key(hass, udot_api, monkeypatch, during_validation):
    """An owner finishing another key rotation wins over an already-open stale editor."""
    entry = await _add_scope(hass, "Reconfigure", ["events"], record_limit=1)
    form = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    if during_validation:
        entered, release = Event(), Event()

        async def validate(_gateway):
            entered.set()
            await release.wait()

        monkeypatch.setattr(gateway.TrafficGateway, "async_validate", validate)
    else:
        hass.config_entries.async_update_entry(entry, data={"api_key": "newer-key"})
    submission = create_task(
        hass.config_entries.flow.async_configure(form["flow_id"], {"api_key": "stale-key"})
    )
    if during_validation:
        try:
            await wait_for(entered.wait(), 5)
            hass.config_entries.async_update_entry(entry, data={"api_key": "newer-key"})
        finally:
            release.set()
    result = await submission
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "credential_changed"
    assert entry.data["api_key"] == "newer-key"


async def test_initial_outage_retries_then_publishes(hass, udot_api):
    """An initial outage schedules HA's retry and does not create all-clear entities."""
    reports, _, _ = udot_api
    reports["weatherstations"] = gateway.FeedError("unavailable")
    form = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    form = await hass.config_entries.flow.async_configure(form["flow_id"], {"api_key": "offline-scope"})
    result = await hass.config_entries.flow.async_configure(form["flow_id"], {"sources": ["weatherstations"]})
    entry = result["result"]
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert not er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    reports["weatherstations"] = []
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state is ConfigEntryState.LOADED


async def test_rejected_shared_key_pauses_events_and_record_publication(hass, udot_api):
    """A rejected credential makes selected records unavailable and starts repair."""
    reports, _, _ = udot_api
    entry = await _add_scope(hass, "Revoked key", ["events"], record_limit=1)
    coord = entry.runtime_data
    report = _entity(hass, entry, "sensor", "events:101:report")
    changes = []
    unsub = hass.bus.async_listen(f"{DOMAIN}_report_changed", changes.append)
    try:
        reports["events"] = gateway.AuthError("synthetic rejection")
        await coord.async_force_refresh()
        await hass.async_block_till_done(wait_background_tasks=True)
        assert not coord.last_update_success
        assert changes == []
        assert hass.states.get(report.entity_id).state == STATE_UNAVAILABLE
        assert list(entry.async_get_active_flows(hass, {"reauth"}))
    finally:
        unsub()


async def test_missing_published_feed_restores_summary_state(hass, udot_api):
    """Detect a source disappearing and returning even when its reports did not change."""
    entry = await _add_scope(hass, "Publication", ["events"], record_limit=1)
    coord = entry.runtime_data
    summary = _entity(hass, entry, "sensor", "events:matching")
    healthy = coord.data
    coord.async_set_updated_data({})
    assert hass.states.get(summary.entity_id).state == STATE_UNAVAILABLE
    coord.async_set_updated_data(healthy)
    assert hass.states.get(summary.entity_id).state == "2"


async def test_explicit_source_removal_requires_valid_scope_ownership(hass, udot_api):
    """Allow retiring a disabled source, including its original unqualified registry ID."""
    entry = await _add_scope(hass, "Retire a feed", ["events", "alerts"], record_limit=1)
    devices, registry = dr.async_get(hass), er.async_get(hass)
    alert = _entity(hass, entry, "sensor", "alerts:matching")
    device = devices.async_get(alert.device_id)
    registry.async_update_entity(alert.entity_id, new_unique_id="legacy-id")
    hass.config_entries.async_update_entry(entry, options={**entry.options, "sources": "events"})
    assert not await udot_utah.async_remove_config_entry_device(hass, entry, device)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "sources": ["events"]})
    assert await udot_utah.async_remove_config_entry_device(hass, entry, device)
    entities.async_cleanup_disabled_sources(hass, entry, ["events"])
    assert devices.async_get(device.id) is None


@pytest.mark.parametrize("interrupt", ["snapshot", "unload"])
async def test_reconciliation_rechecks_publication_after_entity_removal(
    hass, udot_api, monkeypatch, interrupt
):
    """A pending removal cannot publish stale additions or lose discovery after a failed unload."""
    reports, _, _ = udot_api
    entry = await _add_scope(hass, "Discovery race", ["events", "alerts"], record_limit=1)
    coord = entry.runtime_data
    entered, release, pause_started = Event(), Event(), Event()
    original_remove = entities.SelectedRecordEntity.async_remove
    original_pause = entities.async_pause_entity_discovery

    async def pause_removal(entity, *args, **kwargs):
        if entity.unique_id == f"{entry.entry_id}:events:101:report":
            entered.set()
            await release.wait()
        await original_remove(entity, *args, **kwargs)

    async def pause_discovery(*args):
        pause_started.set()
        await original_pause(*args)

    monkeypatch.setattr(entities.SelectedRecordEntity, "async_remove", pause_removal)
    registry = er.async_get(hass)

    def set_reports(number):
        reports["events"] = [{"ID": number, "Description": "Current roadwork"}]
        reports["alerts"] = [{"Id": number, "Message": "Current alert"}]

    publications = []

    @callback
    def report_published(event):
        if (state := event.data["new_state"]) and state.domain == "sensor":
            if (identifier := state.attributes.get("record_id")) in ("501", "502"):
                publications.append(identifier)

    stop_tracking = hass.bus.async_listen(EVENT_STATE_CHANGED, report_published)
    set_reports(501)
    await coord.async_force_refresh()
    try:
        await wait_for(entered.wait(), timeout=5)
        if interrupt == "snapshot":
            set_reports(502)
            # Force a fresh snapshot while the previous one is still being reconciled.
            await coord.async_force_refresh()
            await coord.async_refresh()
        else:
            monkeypatch.setattr(udot_utah, "async_pause_entity_discovery", pause_discovery)
            monkeypatch.setattr(hass.config_entries, "async_unload_platforms", AsyncMock(return_value=False))
            unloading = create_task(udot_utah.async_unload_entry(hass, entry))
            await wait_for(pause_started.wait(), timeout=5)
    finally:
        release.set()
    if interrupt == "unload":
        assert not await unloading
        assert not coord.unloading
    await hass.async_block_till_done(wait_background_tasks=True)
    stop_tracking()
    assert set(publications) == ({"502"} if interrupt == "snapshot" else {"501"})
    for feed in ("events", "alerts"):
        current = 502 if interrupt == "snapshot" else 501
        assert _entity(hass, entry, "sensor", f"{feed}:{current}:report")
        if interrupt == "snapshot":
            assert (
                registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}:{feed}:501:report") is None
            )


async def test_registry_removal_during_add_keeps_deleted_id_out_of_discovery(hass, udot_api, monkeypatch):
    """A user can delete a newly added report before platform registration finishes."""
    reports, _, _ = udot_api
    entry = await _add_scope(hass, "Registry edits", ["events"], record_limit=3)
    registry = er.async_get(hass)
    original_add = EntityPlatform.async_add_entities
    removed_ids = []

    async def delete_new_report(platform, new_entities, *args, **kwargs):
        batch = list(new_entities)
        await original_add(platform, batch, *args, **kwargs)
        for entity in batch:
            if entity.unique_id == f"{entry.entry_id}:events:999:report":
                removed_ids.append(entity.entity_id)
                registry.async_remove(entity.entity_id)

    monkeypatch.setattr(EntityPlatform, "async_add_entities", delete_new_report)
    expiring = _entity(hass, entry, "sensor", "events:102:report")
    reports["events"] = [reports["events"][0], {"ID": 999, "Description": "Temporary roadwork"}]
    await entry.runtime_data.async_force_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(removed_ids) == 1
    assert registry.async_get(removed_ids[0]) is None
    assert registry.async_get(expiring.entity_id) is None
    assert _entity(hass, entry, "sensor", "events:101:report")
