# Copyright 2026 - Foobucket
"""Opt-in endurance checks with real Home Assistant services and synthetic transport."""

import asyncio
import gc
import os
from datetime import UTC, datetime, timedelta
from time import process_time

import psutil
import pytest
from homeassistant.components.camera import async_get_image
from homeassistant.helpers import entity_registry as er
from test_home_assistant import _add_scope, _entity, hass, udot_api

from custom_components.udot_utah import camera, changes, gateway, studio
from custom_components.udot_utah.changes import _evaluate, _State
from custom_components.udot_utah.coordinator import _project
from custom_components.udot_utah.gateway import FeedError, FeedSnapshot
from custom_components.udot_utah.notifications.engine import MAX_HOLDS, MAX_PROFILES, Delivery
from custom_components.udot_utah.notifications.policy import Profile
from custom_components.udot_utah.records import normalize_records
from custom_components.udot_utah.scope import Scope
from custom_components.udot_utah.summaries import Trip
from tools.benchmark import times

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
    bytes_served = 0
    task_counts = []
    cpu_start = process_time()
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
        frames = await asyncio.gather(*(async_get_image(hass, camera_id) for _ in range(8)))
        bytes_served += sum(len(frame.content) for frame in frames)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert not hass.data[camera._POOL]._active
        assert identities() == expected
        rounds += 1
        if rounds % 10 == 0:
            task_counts.append(len(asyncio.all_tasks()))
        if duration:
            await asyncio.sleep(1)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert camera._POOL not in hass.data and not hass.data[studio._USERS]
    print(
        f"{hass.loop.time() - start:.1f}s, {rounds} rounds, {len(metadata)} metadata starts, {len(images.requests)} images, final RSS {process.memory_info().rss}",
        flush=True,
    )
    print(
        f"{bytes_served} bytes delivered to viewers, CPU {process_time() - cpu_start:.2f}s, task counts {task_counts}"
    )


async def test_publication_latency(hass, udot_api, monkeypatch):
    """Separate cold setup, verified response, publication, entity and decision latency."""
    reports, _, _ = udot_api
    reports["events"] = []
    clock = hass.loop.time
    setup = clock()
    entry = await _add_scope(hass, "Timing", ["events", "restareas"], record_limit=1)
    print(f"Cold setup {clock() - setup:.3f}s")
    coord = entry.runtime_data
    client = coord.lease.gateway
    closure_id = _entity(hass, entry, "binary_sensor", "events:is_full_closure").entity_id
    count_id = _entity(hass, entry, "sensor", "events:matching").entity_id
    request = client._async_request
    finished = asyncio.Event()
    unblock = asyncio.Event()
    observed = {}
    rows = []

    async def hold_last(source):
        if source == "restareas":
            await unblock.wait()
        else:
            observed["start"] = clock()
        return await request(source)

    publish = gateway._FeedSlot.publish

    def publish_response(slot, parsed, records, current, ttl):
        publish(slot, parsed, records, current, ttl)
        if slot is client._slots["events"]:
            observed["verified"] = clock()

    def visible():
        observed.setdefault("published", clock())
        if hass.states.get(closure_id).state == "on" and hass.states.get(count_id).state == str(
            len(reports["events"])
        ):
            observed.setdefault("entity", clock())

    def decide(_host, _entry, source, record, kind, *_):
        if source == "events" and kind == "closure_reported":
            observed["decision"] = clock()
            finished.set()

    monkeypatch.setattr(client, "_async_request", hold_last)
    monkeypatch.setattr(gateway._FeedSlot, "publish", publish_response)
    monkeypatch.setattr(changes, "async_notify", decide)
    stop = coord.async_add_listener(visible)
    try:
        for i in range(25):
            reports["events"].append({"ID": i, "IsFullClosure": True})
            finished.clear()
            unblock.clear()
            observed.clear()
            for slot in client._slots.values():
                slot.due_at = -1
            refresh = asyncio.create_task(coord.async_refresh())
            try:
                async with asyncio.timeout(5):
                    await finished.wait()
                assert not refresh.done()
                assert (
                    observed["start"] <= observed["verified"] <= observed["published"] <= observed["decision"]
                )
                assert observed["entity"] <= observed["decision"]
                rows.append(dict(observed))
            finally:
                unblock.set()
                await refresh
                await hass.async_block_till_done(wait_background_tasks=True)
    finally:
        stop()
    for key in ("verified", "published", "entity", "decision"):
        origin = "start" if key == "verified" else "verified"
        print(f"{origin} to {key} ms", times([row[key] - row[origin] for row in rows]))


async def test_winter_burst_with_full_queue(hass, udot_api, monkeypatch):
    """Simulate a busy destination, every allowed profile and widespread changes."""
    from custom_components.udot_utah import notifications

    now = datetime.now(UTC)
    reports, _, _ = udot_api
    reports["events"] = []
    reports["weatherstations"] = []
    entry = await _add_scope(hass, "Storm", ["events", "weatherstations"], record_limit=2)
    hub = Delivery(hass)
    hub.entries[entry.entry_id] = entry
    for n in range(MAX_PROFILES):
        profile = Profile(
            name=f"Trip {n}",
            id=f"rule{n}",
            revision=1,
            owner="test",
            scopes=(entry.entry_id,),
            enabled=True,
            quiet_start="00:00",
            quiet_end="00:00",
        )
        hub.profiles[profile.id] = profile
        hub.running.add(profile.destination)
    monkeypatch.setitem(hass.data, notifications._DELIVERY, hub)
    reports["weatherstations"] = [
        {"Id": i, "SurfaceTemp": 26, "WindSpeedGust": 56, "LastUpdated": int(now.timestamp())}
        for i in range(1000)
    ]
    reports["events"] = [{"Id": i, "IsFullClosure": True} for i in range(210)]
    lag = []
    clock = hass.loop.time
    cpu_start = process_time()
    memory = psutil.Process()
    rss = memory.memory_info().rss
    collections = []
    collecting = 0.0

    def trace_gc(phase, info):
        nonlocal collecting
        if phase == "start":
            collecting = clock()
        else:
            collections.append((info["generation"], round((clock() - collecting) * 1000, 3)))

    async def heartbeat():
        while True:
            start = clock()
            await asyncio.sleep(0.005)
            lag.append(max(0, clock() - start - 0.005))

    pulse = asyncio.create_task(heartbeat())
    gc.callbacks.append(trace_gc)
    try:
        await entry.runtime_data.async_force_refresh()
        await hass.async_block_till_done(wait_background_tasks=True)
    finally:
        gc.callbacks.remove(trace_gc)
        pulse.cancel()
        await asyncio.gather(pulse, return_exceptions=True)
    assert len(hub.holds) == MAX_HOLDS
    assert all(key + ":overflow" in hub.ledger for key in hub.profiles)
    assert len(entry.runtime_data.data["weatherstations"].matches) == 1000
    print(
        f"Storm {MAX_PROFILES} profiles, {len(hub.holds)} queued, loop lag ms {times(lag)}, "
        f"CPU {process_time() - cpu_start:.2f}s, RSS delta bytes {memory.memory_info().rss - rss}, "
        f"longest GC (generation, ms) {max(collections, key=lambda c: c[1], default=None)}"
    )


@pytest.mark.parametrize("scene", ["interchange", "divided_highway", "canyon"])
def test_synthetic_corridor_ambiguity(scene):
    """Measure false matches and missed reports with and without metadata filters."""
    settings = {
        "mode": "corridor",
        "buffer_mi": 0.5,
        "corridor": {"type": "LineString", "coordinates": [[-111, 40], [-111, 40.1]]},
    }
    road = "SR-100" if scene == "canyon" else "I-15"
    fields = {"RoadwayName": road, "DirectionOfTravel": "NB", "Latitude": 40.05, "Longitude": -111}
    alternative = {
        "interchange": {"RoadwayName": "I-80", "Longitude": -111.001},
        "divided_highway": {"DirectionOfTravel": "SB", "Longitude": -111.0002},
        "canyon": {"RoadwayName": "SR-110", "Longitude": -111.007},
    }[scene]
    reports = normalize_records(
        "events",
        [
            dict(fields, Id=1),
            dict(fields, Id=2, DirectionOfTravel=None),
            {**fields, **alternative, "Id": 3},
            {**fields, **alternative, "RoadwayName": None, "DirectionOfTravel": None, "Id": 4},
            # The same posted road and direction do not identify a particular ramp or lane.
            dict(fields, Id=5, Longitude=alternative["Longitude"]),
        ],
    )
    true_ids = {"1", "2"}
    outcomes = []
    for filters in (
        {},
        {"roads": road, "direction": "NB"},
        {"roads": road, "direction": "NB", "strict": True},
    ):
        selected = Scope.create({**settings, "feed_options": {"events": filters}})
        ids = {r.identifier for r in selected.project("events", reports)[0]}
        outcomes.append((len(ids - true_ids), len(true_ids - ids)))
    print(f"{scene} (false positives, misses) geometry, road/direction, strict {outcomes}")
    assert outcomes == [(3, 0), (2, 0), (1, 1)]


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
