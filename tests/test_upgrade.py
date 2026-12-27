# Copyright 2026 - Foobucket
"""Rehearse a v1.4.0 upgrade using its synthetic Home Assistant registry and settings."""

import asyncio
import json
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
from types import MappingProxyType
from unittest.mock import patch

import pytest
from homeassistant import backup_restore
from homeassistant.components.backup.manager import CoreBackupReaderWriter
from homeassistant.config_entries import ConfigEntry, ConfigEntryDisabler, ConfigEntryState
from homeassistant.const import __version__ as core_version
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store
from homeassistant.util.yaml import load_yaml_dict
from test_entity_lifecycle import _refresh
from test_home_assistant import _TEST_KEY, _add_scope, hass, udot_api

from custom_components.udot_utah import notifications
from custom_components.udot_utah.config_flow import UdotConfigFlow
from custom_components.udot_utah.definitions import DOMAIN
from custom_components.udot_utah.notifications.policy import Profile
from custom_components.udot_utah.units import unit_preference

__all__ = ["hass", "udot_api"]

_ROOT = Path(__file__).resolve().parents[1]
_BASELINE = json.loads((_ROOT / "tests/fixtures/v1_4_0.json").read_text(encoding="utf-8"))


def _entry(**changes):
    """Reconstruct a stored config entry without repeating setup or supplying a real key."""
    values = {
        "version": _BASELINE["version"],
        "minor_version": _BASELINE["minor_version"],
        "title": _BASELINE["title"],
        "domain": DOMAIN,
        "data": {"api_key": _TEST_KEY},
        "options": _BASELINE["options"].copy(),
        "source": "user",
        "discovery_keys": MappingProxyType({}),
        "unique_id": None,
        "subentries_data": (),
    }
    return ConfigEntry(**(values | changes))


def _restore_registry(hass, entry):
    """Seed the 70 released entity identities and their original parent devices."""
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    saved = {}
    for tail, (entity_id, disabled) in _BASELINE["entity_ids"].items():
        domain, object_id = entity_id.split(".", 1)
        key = entry.entry_id if tail == "refresh" else f"{entry.entry_id}:{tail.split(':')[0]}"
        device = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, key)})
        item = registry.async_get_or_create(
            domain,
            DOMAIN,
            f"{entry.entry_id}:{tail}",
            config_entry=entry,
            device_id=device.id,
            suggested_object_id=object_id,
            disabled_by=er.RegistryEntryDisabler(disabled) if disabled else None,
        )
        assert item.entity_id == entity_id
        saved[tail] = item
    return saved


def test_legacy_surface():
    """Existing action calls, blueprint inputs and flow step IDs remain usable."""
    for step in _BASELINE["flow_steps"]:
        assert hasattr(UdotConfigFlow, f"async_step_{step}")
    assert unit_preference({}) == _BASELINE["legacy_unit_system"]
    actions = load_yaml_dict(_ROOT / "custom_components" / DOMAIN / "services.yaml")
    for service, fields in _BASELINE["actions"].items():
        assert set(actions[service]["fields"]) == set(fields)
    for name, inputs in _BASELINE["blueprints"].items():
        blueprint = load_yaml_dict(_ROOT / "blueprints/automation" / DOMAIN / f"{name}.yaml")["blueprint"]
        assert list(blueprint["input"]) == inputs


async def test_upgrade_preserves_registry(hass, udot_api):
    """Load an existing scope twice and roll its options back after an opt-in change."""
    reports, _, _ = udot_api
    reports.update(_BASELINE["reports"])
    for key, fields in _BASELINE["overrides"].items():
        reports[key][0].update(fields)
    entry = _entry(disabled_by=ConfigEntryDisabler.USER)
    await hass.config_entries.async_add(entry)
    saved = _restore_registry(hass, entry)
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    area = ar.async_get(hass).async_create("Entry hall")
    report = "events:101:report"
    station = "weatherstations:505:air_temperature"
    disabled = "weatherstations:505:relative_humidity"
    enabled = "weatherstations:505:dewpoint_temp"
    saved[report] = registry.async_update_entity(
        saved[report].entity_id, name="My exit", new_entity_id="sensor.my_exit", area_id=area.id
    )
    devices.async_update_device(saved[report].device_id, area_id=area.id, name_by_user="My traffic")
    saved[disabled] = registry.async_update_entity(
        saved[disabled].entity_id, disabled_by=er.RegistryEntryDisabler.USER
    )
    saved[enabled] = registry.async_update_entity(saved[enabled].entity_id, disabled_by=None)
    registry.async_update_entity_options(
        saved[station].entity_id,
        "sensor",
        {
            "unit_of_measurement": "°C",
            "display_precision": 0,
        },
    )
    registry.async_update_entity_options(saved[station].entity_id, "conversation", {"should_expose": False})

    assert await hass.config_entries.async_set_disabled_by(entry.entry_id, None)
    for attempt in range(2):
        if attempt:
            assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert entry.state is ConfigEntryState.LOADED and entry.options == _BASELINE["options"]
        current = er.async_entries_for_config_entry(registry, entry.entry_id)
        assert {i.unique_id.removeprefix(entry.entry_id + ":") for i in current} == set(saved)
        for key, before in saved.items():
            item = registry.async_get(before.entity_id)
            assert item.id == before.id and item.unique_id == before.unique_id
            # The fixture starts with the entire entry disabled. That temporary
            # disabler must clear without changing the per-entity preferences.
            expected = _BASELINE["entity_ids"][key][1]
            if key == disabled:
                expected = er.RegistryEntryDisabler.USER
            elif key == enabled:
                expected = None
            assert item.device_id == before.device_id and item.disabled_by == expected
            if item.disabled_by is None:
                assert hass.states.get(before.entity_id) is not None
        item = registry.async_get("sensor.my_exit")
        assert item.name == "My exit" and item.area_id == area.id
        device = devices.async_get(item.device_id)
        assert device.name_by_user == "My traffic" and device.area_id == area.id
        temperature = registry.async_get(saved[station].entity_id)
        assert temperature.options["sensor"]["display_precision"] == 0
        assert temperature.options["conversation"]["should_expose"] is False
        assert hass.states.get(temperature.entity_id).attributes["unit_of_measurement"] == "°C"
        assert not hass.data[notifications._DELIVERY].profiles

    # A customized report survives disappearance from complete metadata.
    prior = reports["events"].pop(0)
    await _refresh(hass, entry)
    assert registry.async_get("sensor.my_exit").id == saved[report].id
    reports["events"].insert(0, prior)
    await _refresh(hass, entry)
    assert hass.states.get("sensor.my_exit") is not None

    # Restoring the saved options must work without reconstructing the entry.
    for options in ({**entry.options, "enhanced_ui": False}, _BASELINE["options"]):
        hass.config_entries.async_update_entry(entry, options=options)
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert registry.async_get("sensor.my_exit").id == saved[report].id
    assert entry.options == _BASELINE["options"]
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not er.async_entries_for_config_entry(registry, entry.entry_id)


async def test_legacy_flow_defaults(hass, udot_api):
    """Check the previous unit and mode defaults in the actual Home Assistant form."""
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    defaults = flow["data_schema"]({"api_key": _TEST_KEY})
    assert _BASELINE["user_defaults"].items() <= defaults.items()
    hass.config_entries.flow.async_abort(flow["flow_id"])


async def test_future_entry_preserves_settings(hass, udot_api):
    """Reject a future major schema before requesting a feed or writing any settings."""
    future = _entry(version=100)
    await hass.config_entries.async_add(future)
    assert future.state is ConfigEntryState.MIGRATION_ERROR
    assert future.options == _BASELINE["options"] and not udot_api[1]


async def test_future_notification_data_is_untouched(hass):
    """An unknown future store must survive a rollback without being overwritten."""
    future = Store(hass, 100, f"{DOMAIN}.notifications", private=True, atomic_writes=True)
    data = {"profiles": [{"future": True}]}
    await future.async_save(data)
    await notifications.async_setup_notifications(hass)
    assert notifications._DELIVERY not in hass.data
    assert await future.async_load() == data


async def test_interrupted_private_write(hass):
    """An aborted save before replacement must preserve the last persisted preferences."""
    await notifications.async_setup_notifications(hass)
    delivery = hass.data[notifications._DELIVERY]
    saved = delivery.snapshot()
    await delivery.store.async_save(saved)
    with patch.object(delivery.store, "_async_write_data", side_effect=OSError("interrupted")):
        with pytest.raises(OSError):
            await delivery.store.async_save({"profiles": [{}]})
    recovered = Store(hass, 1, f"{DOMAIN}.notifications", private=True, atomic_writes=True)
    assert await recovered.async_load() == saved


async def test_restore_core_configuration(hass, udot_api, tmp_path_factory):
    """Round-trip a synthetic installation through Core's encrypted backup and restore code."""
    entry = await _add_scope(hass, "Restore trip", ["events"], record_limit=2)
    delivery = hass.data[notifications._DELIVERY]
    profile = Profile("Morning", (entry.entry_id,), "owner", "local", 1)
    delivery.profiles[profile.id] = profile
    await delivery.store.async_save(delivery.snapshot())
    source = Path(hass.config.path())
    archive = tmp_path_factory.mktemp("archive") / "synthetic.tar"
    restored = tmp_path_factory.mktemp("restore")
    writer = CoreBackupReaderWriter(hass)
    # Flush the registry, entries and asynchronous store writes before taking the snapshot.
    await hass.async_stop(force=True)
    await hass.async_block_till_done()

    def round_trip():
        (source / "configuration.yaml").write_text("homeassistant: {}\n", encoding="utf-8")
        with closing(sqlite3.connect(source / "home-assistant_v2.db")) as db:
            db.execute("CREATE TABLE sentinel AS SELECT 42 AS sample")
            db.commit()
        password = secrets.token_urlsafe(24)
        meta = {"compressed": True, "homeassistant": {"version": core_version}, "protected": True}
        writer._mkdir_and_generate_backup_contents(meta, True, password, archive)
        # The restore target is a new empty directory. Never point this at a live host.
        assert not any(restored.iterdir()) and restored != source
        instruction = {
            "path": str(archive),
            "password": password,
            "restore_database": True,
            "restore_homeassistant": True,
            "remove_after_restore": True,
        }
        (restored / backup_restore.RESTORE_BACKUP_FILE).write_text(json.dumps(instruction), encoding="utf-8")
        assert backup_restore.restore_backup(str(restored))
        assert not archive.exists()
        for path in (
            "configuration.yaml",
            f"custom_components/{DOMAIN}/manifest.json",
            f"custom_components/{DOMAIN}/www/panel.js",
            ".storage/core.config_entries",
            ".storage/core.entity_registry",
            ".storage/core.device_registry",
            f".storage/{DOMAIN}.notifications",
        ):
            assert (source / path).read_bytes() == (restored / path).read_bytes(), path
        with closing(sqlite3.connect(restored / "home-assistant_v2.db")) as db:
            assert db.execute("SELECT sample FROM sentinel").fetchone() == (42,)

    await asyncio.to_thread(round_trip)


async def test_21_profile_and_preferences(hass, udot_api):
    """Load a 2.1 store before setup, keep its opt-ins and avoid replay on startup."""
    entry = _entry(
        options={
            **_BASELINE["options"],
            "sources": ["events"],
            "unit_system": "metric",
            "trip_summaries": True,
        }
    )
    legacy = {
        "name": "Work",
        "owner": "resident",
        "scopes": [entry.entry_id],
        "id": "morning",
        "revision": 3,
        "language": "es",
        "enabled": False,
        "departure": "07:30",
        "departure_lead": 25,
        "mobile_buttons": "review",
        "recover": True,
        "temperature": 29,
        "quiet_mode": "hold",
    }
    store = Store(hass, 1, f"{DOMAIN}.notifications", private=True, atomic_writes=True)
    await store.async_save({"profiles": [legacy], "ledger": {}, "pending": {}, "decisions": []})
    await hass.config_entries.async_add(entry)
    assert entry.state is ConfigEntryState.LOADED
    await hass.async_block_till_done(wait_background_tasks=True)
    delivery = hass.data[notifications._DELIVERY]
    profile = delivery.profiles["morning"]
    assert profile.owner == "resident" and profile.revision == 3 and profile.language == "es"
    assert profile.temperature == 29 and profile.reminder_time == "07:05" and profile.recover
    assert not profile.enabled and not profile.consecutive_weather
    assert not delivery.watches and not delivery.decisions
    assert entry.runtime_data.uses_metric and "duration_minutes" not in entry.options
