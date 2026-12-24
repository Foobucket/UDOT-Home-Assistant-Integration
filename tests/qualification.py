# Copyright 2026 - Foobucket
"""Opt-in endurance checks with real Home Assistant services and synthetic transport."""

import asyncio
import gc
import os
from datetime import UTC, datetime, timedelta

import psutil
import pytest
from homeassistant.components.camera import async_get_image
from homeassistant.helpers import entity_registry as er
from test_home_assistant import _add_scope, _entity, hass, udot_api

from custom_components.udot_utah import camera, studio
from custom_components.udot_utah.changes import _evaluate, _State
from custom_components.udot_utah.coordinator import _project
from custom_components.udot_utah.gateway import FeedError, FeedSnapshot
from custom_components.udot_utah.records import normalize_records
from custom_components.udot_utah.scope import Scope
from custom_components.udot_utah.summaries import Trip

__all__ = ["hass", "udot_api"]


def test_simulated_day():
    """Replay minute ticks, recurring closures, partial observations and recoveries."""
    now = datetime(2026, 11, 1, tzinfo=UTC)
    scope = Scope.create({"mode": "statewide"})
    state = _State()
    previous = {}
    alerts = 0
    for minute in range(1440):
        tick = now + timedelta(minutes=minute)
        record = {
            "ID": 1 + minute // 60,
            "Description": "Lane work",
            "IsFullClosure": minute % 60 in range(10, 25),
        }
        snapshot = FeedSnapshot(normalize_records("events", [record]), minute % 60 != 40, tick)
        previous = _project(scope, {"events": snapshot}, previous)
        trip = Trip(previous, scope, {}, False)
        state, events = _evaluate(trip, state, tick)
        alerts += len(events)
        state, repeat = _evaluate(trip, state, tick)
        assert not repeat
    assert alerts >= 48
    print(f"1440 simulated minutes, {alerts} transitions, no duplicate replay")


@pytest.mark.asyncio
async def test_reload_and_soak(hass, udot_api):
    """Mix registry reloads, concurrent camera use and feed failures on a running loop."""
    reports, metadata, images = udot_api
    original = reports["events"]
    entry = await _add_scope(hass, "Bench", ["events", "cameras", "weatherstations"], record_limit=5)
    registry = er.async_get(hass)

    def identities():
        return {
            item.unique_id: item.entity_id
            for item in er.async_entries_for_config_entry(registry, entry.entry_id)
        }

    expected = identities()
    camera_id = _entity(hass, entry, "camera", "cameras:303:view:404").entity_id
    process = psutil.Process()
    rss = []
    start = hass.loop.time()
    for cycle in range(100):
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert identities() == expected
        assert len(hass.data[studio._USERS]) == hass.data[camera._POOL].users == 1
        if cycle % 10 == 9:
            await hass.async_add_executor_job(gc.collect)
            rss.append(process.memory_info().rss)
    print("100 reloads, resident memory samples (bytes)", rss, flush=True)
    rounds = 0
    duration = float(os.environ.get("UDOT_SOAK_SECONDS", "0"))
    while rounds < 10 or hass.loop.time() - start < duration:
        reports["events"] = (
            FeedError("Synthetic outage")
            if rounds % 20 == 5
            else [dict(original[0], IsFullClosure=bool(rounds % 2)), original[1]]
        )
        client = entry.runtime_data.lease.gateway
        await client.async_refresh(["events"], force=True)
        await entry.runtime_data.async_refresh()
        await asyncio.gather(*(async_get_image(hass, camera_id) for _ in range(8)))
        await hass.async_block_till_done(wait_background_tasks=True)
        assert not hass.data[camera._POOL]._active
        assert identities() == expected
        rounds += 1
        if duration:
            await asyncio.sleep(1)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert camera._POOL not in hass.data and not hass.data[studio._USERS]
    print(
        f"{hass.loop.time() - start:.1f}s, {rounds} rounds, {len(metadata)} metadata starts, {len(images.requests)} images, final RSS {process.memory_info().rss}",
        flush=True,
    )


async def test_recorder_writes(hass, udot_api):
    """Compare ordinary state history with timestamp activity after a forced refresh."""
    import sqlite3
    from contextlib import closing

    from homeassistant.components.recorder import get_instance
    from homeassistant.helpers.recorder import async_initialize_recorder
    from homeassistant.setup import async_setup_component

    async_initialize_recorder(hass)
    assert await async_setup_component(hass, "recorder", {"recorder": {"commit_interval": 0}})
    await hass.async_start()
    instance = get_instance(hass)
    entry = await _add_scope(hass, "History", ["events", "weatherstations"], record_limit=3)
    database = hass.config.path("home-assistant_v2.db")

    def counts():
        """Group committed rows by their entity in a throwaway Recorder database."""
        with closing(sqlite3.connect(database)) as conn:
            return dict(
                conn.execute(
                    "SELECT states_meta.entity_id, count(*) FROM states JOIN states_meta USING(metadata_id) GROUP BY states_meta.entity_id"
                )
            )

    await instance.async_block_till_done()
    before = await hass.async_add_executor_job(counts)
    await entry.runtime_data.async_force_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    await instance.async_block_till_done()
    after = await hass.async_add_executor_job(counts)
    rows = {
        entity: count - before.get(entity, 0)
        for entity, count in after.items()
        if before.get(entity) != count
    }
    assert before
    print(f"Recorder entities {len(before)}, changed rows {rows}")
    assert all("last_success" in entity for entity in rows)
