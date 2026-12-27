# Copyright 2026 - Foobucket

"""Verify publication order, scheduling and the shared budget with no network access."""

import asyncio
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from unittest.mock import Mock

import pytest
from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from test_home_assistant import _add_scope, _entity, hass, udot_api
from test_source_boundary import _Response, _Session

from custom_components.udot_utah import changes, coordinator, gateway
from custom_components.udot_utah.definitions import FEEDS
from custom_components.udot_utah.records import normalize_records
from custom_components.udot_utah.scope import Scope
from custom_components.udot_utah.summaries import Trip

__all__ = ["hass", "udot_api"]


async def test_ready_events_reach_entities_and_alerts_before_a_slow_source(hass, udot_api, monkeypatch):
    """Changes must arrive exactly once, before the final sibling finishes."""
    reports, _, _ = udot_api
    reports["events"] = []
    entry = await _add_scope(hass, "Ready feeds", ["events", "alerts", "restareas"], record_limit=1)
    coord = entry.runtime_data
    client = coord.lease.gateway
    request = client._async_request
    blocked, release, delivered = asyncio.Event(), asyncio.Event(), asyncio.Event()
    sent = []
    received = []

    async def request_one(name):
        if name == "restareas":
            blocked.set()
            await release.wait()
        return await request(name)

    def notify(_hass, _entry, source, record, kind, *_):
        if source == "events":
            sent.append((record.identifier, kind))
            delivered.set()

    monkeypatch.setattr(client, "_async_request", request_one)
    monkeypatch.setattr(changes, "async_notify", notify)
    listen = hass.bus.async_listen(coordinator.REPORT_CHANGED, callback(lambda e: received.append(e.data)))
    reports["events"] = [{"Id": 1, "IsFullClosure": True}]
    refresh = asyncio.create_task(coord.async_force_refresh())
    try:
        async with asyncio.timeout(5):
            await blocked.wait()
            await delivered.wait()
        assert not refresh.done()
        assert client.health(["restareas"])["restareas"]["status"] == "refreshing"
        assert coord.data["events"].matches[0].identifier == "1"
        closure = _entity(hass, entry, "binary_sensor", "events:is_full_closure")
        assert hass.states.get(closure.entity_id).state == "on"
        # A partial batch must not add registry identities while another feed is pending.
        assert (
            er.async_get(hass).async_get_entity_id("sensor", "udot_utah", f"{entry.entry_id}:events:1:report")
            is None
        )
    finally:
        release.set()
        await refresh
        await hass.async_block_till_done(wait_background_tasks=True)
        listen()
    assert [(e["record_id"], e["change"]) for e in received] == [("1", "added")]
    assert sent == [("1", "closure_reported")]
    assert _entity(hass, entry, "sensor", "events:1:report")


async def test_unload_cancels_waiting_requests(hass, udot_api, monkeypatch):
    """An old entry must release the entire batch when a key rotates or a scope unloads."""
    entry = await _add_scope(hass, "Retired", ["events", "cameras"], record_limit=1)
    coord = entry.runtime_data
    client = coord.lease.gateway
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def wait_for_reply(name):
        started.set()
        try:
            await asyncio.Future()
        finally:
            cancelled.set()

    monkeypatch.setattr(client, "_async_request", wait_for_reply)
    refresh = asyncio.create_task(coord.async_force_refresh())
    async with asyncio.timeout(5):
        await started.wait()
        assert await hass.config_entries.async_unload(entry.entry_id)
        await cancelled.wait()
        await refresh
    assert not client._budget.waiting
    before = coord.data
    await coord._async_ready({"events": gateway.FeedSnapshot()})
    assert coord.data is before


async def test_newer_shared_poll_supersedes_worker(hass, udot_api):
    """Advance the gateway while a scope is projecting the previous revision."""
    reports, _, _ = udot_api
    entry = await _add_scope(hass, "Shared cache", ["events"], record_limit=1)
    coord = entry.runtime_data
    client = coord.lease.gateway
    reports["events"] = [{"Id": 2}]
    older = await client.async_refresh(("events",), force=True)
    reports["events"] = [{"Id": 3}]
    newer = await client.async_refresh(("events",), force=True)
    await coord._async_ready(older)
    assert coord.data["events"].snapshot is newer["events"]
    assert coord.data["events"].matches[0].identifier == "3"
    await coord._async_ready(newer)
    assert not coord._interim
    assert coordinator._project(coord.scope, newer, coord.data)["events"] is coord.data["events"]


async def test_unload_during_projection(hass, udot_api, monkeypatch):
    """An executor finishing after unload must discard its candidate."""
    entry = await _add_scope(hass, "Leaving", ["events"], record_limit=1)
    coord = entry.runtime_data

    async def finish(*_args):
        coord.unloading = True
        return {}

    with monkeypatch.context() as patch:
        patch.setattr(type(hass), "async_add_executor_job", finish)
        assert await coord._async_project_current({"events": gateway.FeedSnapshot()}) is coord.data
    coord.unloading = False


async def test_health_is_on_demand_and_scoped():
    """Separate startup, retry and rejected rows without any outbound requests."""
    client = gateway.TrafficGateway(Mock(), "synthetic")
    assert client.health(["events"])["events"]["status"] == "pending"
    slot = client._slots["events"]
    slot.snapshot = gateway.FeedSnapshot(error=gateway.INCOMPLETE_FEED, rejected_rows=1)
    assert client.health(["events"])["events"]["status"] == "incomplete"
    slot.snapshot = gateway.FeedSnapshot(error="failed")
    assert client.health(["events"])["events"]["status"] == "unavailable"
    assert client.health(["events"])["events"]["http_starts"] == 0


@pytest.mark.parametrize("status", [429, 503])
@pytest.mark.parametrize("hint", ["120", "date", "invalid", "-1", "1e100", "9" * 400])
async def test_overload_hints_apply_across_keys(status, hint):
    """Treat HTTP dates and seconds identically for both provider pause statuses."""
    desired = {
        "120": 120,
        "date": 120,
        "1e100": gateway.MAX_PROVIDER_PAUSE_SECONDS,
        "9" * 400: gateway.MAX_PROVIDER_PAUSE_SECONDS,
    }.get(hint, gateway.DEFAULT_PAUSE_SECONDS)
    if hint == "date":
        hint = format_datetime(datetime.now(UTC) + timedelta(minutes=2), usegmt=True)
    budget = gateway.RequestBudget()
    session = _Session(_Response(status=status, headers={"Retry-After": hint}))
    first = gateway.TrafficGateway(session, "synthetic-a", budget)
    other = gateway.TrafficGateway(session, "synthetic-b", budget)
    await first.async_refresh(("events",))
    await other.async_refresh(("alerts",), force=True)
    assert len(session.calls) == 1
    assert other.health(["alerts"])["alerts"]["status"] == "paused"
    assert other.diagnostics(["alerts"])["provider_pause_remaining_s"] == pytest.approx(desired, abs=2)


async def test_rolling_public_request_budget(monkeypatch):
    """Use the production spacing on a synthetic monotonic clock."""
    loop = asyncio.get_running_loop()
    start = loop.time()
    clock = start
    pause = asyncio.sleep
    starts = []

    async def advance(delay):
        nonlocal clock
        clock += delay
        await pause(0)

    monkeypatch.setattr(loop, "time", lambda: clock)
    monkeypatch.setattr(gateway.asyncio, "sleep", advance)
    budget = gateway.RequestBudget()
    for index in range(50):
        await budget.async_reserve(is_key_check=index % 5 == 0, owner=index % 3, priority=index % 60)
        starts.append(loop.time())
    assert all(sum(t <= instant < t + 60 for instant in starts) <= 10 for t in starts)
    assert starts[-1] - start == pytest.approx(49 * gateway.REQUEST_SPACING_SECONDS)


async def test_auth_failure_during_an_interim_commit(monkeypatch):
    """A shared credential can be invalidated after both siblings have finished."""
    monkeypatch.setattr(gateway, "REQUEST_SPACING_SECONDS", 0)
    blocked = asyncio.Event()
    finished = asyncio.Event()
    client = gateway.TrafficGateway(Mock(), "synthetic")
    get_feed = client._async_get_feed

    async def complete(source, *args, **kwargs):
        if source == "cameras":
            await blocked.wait()
            finished.set()
        return await get_feed(source, *args, **kwargs)

    async def commit(_snapshots):
        blocked.set()
        await finished.wait()
        client._reject_key()

    monkeypatch.setattr(client, "_async_get_feed", complete)
    for name in FEEDS:
        client._slots[name].due_at = float("inf")
    async with asyncio.timeout(5):
        with pytest.raises(gateway.AuthError):
            await client.async_refresh(("events", "cameras"), publish=commit)
    assert client.health(["events"])["events"]["status"] == "rejected"


def test_reuse_schedules_across_unrelated_edits_and_expiry():
    """An ended window retains its own identity, and an unrelated edit reuses it."""
    now = datetime(2027, 1, 1, 6, tzinfo=UTC)
    start = int(now.timestamp())
    periods = [{"StartDate": start + n, "EndDate": start + n + 3600} for n in (0, 43200)]
    rows = [{"Id": "A", "IsFullClosure": True, "TrafficRestrictions": periods}, {"Id": "B"}]
    scope = Scope.create({"mode": "statewide"})

    def project(previous):
        snap = gateway.FeedSnapshot(normalize_records("events", rows), True)
        return coordinator._project(scope, {"events": snap}, previous)

    initial = project({})
    shared = coordinator._project(scope, {"events": initial["events"].snapshot}, {})
    assert shared["events"].schedules["A"] is initial["events"].schedules["A"]
    state, _ = changes._evaluate(Trip(initial, scope, {}, False), changes._State(), now)
    rows[1]["Description"] = "edited"
    updated = project(initial)
    assert updated["events"].schedules["A"] is initial["events"].schedules["A"]
    trip = Trip(updated, scope, {}, False)
    state, _ = changes._evaluate(trip, state, now)
    state, result = changes._evaluate(trip, state, now + timedelta(hours=1))
    assert [(c.kind, c.window) for c in result] == [("window_ended", (now, now + timedelta(hours=1)))]
    assert state.due == now + timedelta(hours=12)
    state, result = changes._evaluate(trip, state, now + timedelta(hours=12))
    assert result[0].window == (now + timedelta(hours=12), now + timedelta(hours=13))
    no_windows = project(updated)
    assert no_windows["events"].schedules["A"] is updated["events"].schedules["A"]


def test_age_override_invalidates_unchanged_observations():
    """Changing an age limit immediately excludes an older winning reading."""
    now = datetime(2027, 1, 1, tzinfo=UTC)
    rows = normalize_records(
        "weatherstations", [{"Id": 1, "LastUpdated": int(now.timestamp()) - 600, "SurfaceTemp": 31}]
    )
    scope = Scope.create({"mode": "statewide"})
    projected = coordinator._project(scope, {"weatherstations": gateway.FeedSnapshot(rows, True)}, {})
    trip = Trip(projected, scope, {}, False)
    state, _ = changes._evaluate(trip, changes._State(), now)
    assert state.due is not None
    cached, emitted = changes._evaluate(trip, state, now)
    assert cached.due == state.due and not emitted
    brief = replace(trip, options={"freshness_minutes": {"weatherstations": 5}})
    expired, emitted = changes._evaluate(brief, state, now)
    assert expired.due is None and emitted[0].kind == "stale"
    failed = replace(projected["weatherstations"], snapshot=gateway.FeedSnapshot())
    outage, _ = changes._evaluate(replace(trip, feeds={"weatherstations": failed}), state, now)
    assert outage.readings["lowest_surface"]["coverage"] == "unavailable"
