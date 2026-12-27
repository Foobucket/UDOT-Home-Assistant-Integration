# Copyright 2026 - Foobucket
"""Exercise private policies without contacting external destinations."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.exceptions import Unauthorized
from test_home_assistant import hass

from custom_components.udot_utah import notifications as api
from custom_components.udot_utah.notifications import engine
from custom_components.udot_utah.notifications.engine import Delivery, _command
from custom_components.udot_utah.notifications.policy import PERSISTENT, TRIGGERS, Fact, Profile
from custom_components.udot_utah.notifications.render import render, sample

__all__ = ["hass"]
NOW = datetime(2027, 1, 4, 12, 0, tzinfo=UTC)
OWNER = "admin"
BASE = Profile(
    "Trip",
    ("trip",),
    OWNER,
    "local",
    1,
    enabled=True,
    triggers=TRIGGERS,
    quiet_start="00:00",
    quiet_end="00:00",
    timezone="UTC",
    style="rich",
    destination="script.udot_speaker",
)
FIRST = replace(sample("first"), scope="trip")
SECOND = replace(sample("second"), scope="trip", record=replace(sample("second").record, identifier="other"))


def test_rules():
    """A rule is evaluated against a matched scope, local clock and weather evidence."""
    for options in (
        {"days": [-1]},
        {"days": None},
        {"scopes": "x"},
        {"scopes": [""]},
        {"quiet_end": "24:00"},
        {"destination": "lock.open"},
        {"burst": True},
        {"triggers": ["unknown"]},
        {"enabled": "yes"},
        {"temperature": float("inf")},
        {"timezone": "No/SuchCity"},
        {"direction": "\n"},
    ):
        with pytest.raises(ValueError):
            replace(BASE, **options)
    timed = replace(BASE, start="19:00", end="03:00", days=(0,), quiet_start="23:30", quiet_end="01:30")
    assert timed.permitted(NOW) == "outside_schedule"
    assert timed.permitted(NOW + timedelta(hours=13)) == "quiet_hold"
    assert timed.permitted(NOW + timedelta(hours=12, minutes=90)) == "eligible"
    assert timed.permitted(NOW + timedelta(hours=15)) == "outside_schedule"
    assert not BASE.matches(replace(FIRST, scope="other"))
    assert BASE.matches(replace(FIRST, kind="overflow"))
    assert BASE.matches(replace(FIRST, kind="feed_failed", record=None))
    assert BASE.matches(replace(FIRST, kind="window_started"))
    assert BASE.matches(replace(FIRST, kind="closure_withdrawn"))
    assert not replace(BASE, roads="I-1").matches(FIRST)
    assert not replace(BASE, direction="South").matches(FIRST)
    assert not replace(BASE, severity="High").matches(FIRST)
    assert replace(BASE, roads="I-15", severity="Unknown", direction="northbound").matches(FIRST)
    assert not replace(BASE, triggers=("weather",)).matches(FIRST)
    assert not replace(BASE, direction="inbound").matches(FIRST)
    assert FIRST.identity(BASE) == replace(FIRST, scope="alternate").identity(BASE)
    assert FIRST.identity(BASE) != replace(FIRST, scope="alternate").identity(replace(BASE, group=False))
    assert FIRST.identity(BASE) != FIRST.identity(replace(BASE, id="partner"))
    assert replace(FIRST, kind="window_ended").category == "expired"
    assert replace(FIRST, kind="schedule_changed").category == "scheduled"


def test_text_and_weather():
    """Privacy applies to title and body. Secondary language never invents a reopening."""
    stamp = int(NOW.timestamp())
    rec = replace(
        FIRST.record,
        attributes={
            "start_date": stamp - 60,
            "planned_end_date": stamp + 45,
            "last_updated": stamp - 120,
            "is_full_closure": True,
            "location": "https://example.invalid/?token=test",
        },
    )
    fact = replace(FIRST, record=rec, after_gap=True)
    rich = render(replace(BASE, alias="Work"), fact, NOW)
    assert "Work" not in str(render(replace(BASE, alias="Work", destination=PERSISTENT), fact, NOW))
    assert "I-15" not in render(replace(BASE, fields=("age",)), fact, NOW)["message"]
    assert not replace(BASE, kinds=["removed"]).matches(fact)
    assert "Work" in rich["title"] and "2 min" in rich["message"]
    assert "UTC" in rich["message"] and "token" not in rich["message"]
    assert "Reopening unconfirmed" in render(BASE, sample("removed"), NOW)["message"]
    withdrawn = replace(
        fact, kind="closure_withdrawn", record=replace(rec, attributes={"is_full_closure": False})
    )
    assert "Reopening unconfirmed" in render(BASE, withdrawn, NOW)["message"]
    for kind in ("removed", "left_scope", "window_ended"):
        alert = replace(fact, source="alerts", record=replace(rec, source="alerts", attributes={}), kind=kind)
        assert "Reopening" not in render(BASE, alert, NOW)["message"]
        assert "reapertura" not in render(replace(BASE, language="es"), alert, NOW)["message"]
    assert "events" in render(BASE, sample("lost"), NOW)["message"]
    assert "cambios" in render(replace(BASE, language="es", style="voice"), fact, NOW, count=3)["message"]
    assert "Timing uncertain" in render(BASE, replace(fact, phase="unknown"), NOW)["message"]
    for lang in ["en", "es"]:
        for style in ["short", "voice", "rich", "private"]:
            for scenario in ["first", "second", "edited", "removed", "lost"]:
                message = render(replace(BASE, language=lang, style=style), sample(scenario), NOW)
                assert message["title"] and message["message"]
                if style == "private":
                    assert "282" not in str(message) and "I-15" not in str(message)
    station = replace(
        rec,
        source="weatherstations",
        attributes={"surface_temp": 32},
        measurement_units={"surface_temp": "°F"},
    )
    weather = Fact("trip", "weatherstations", station, "updated")
    assert BASE.matches(weather)
    assert not replace(BASE, temperature=31).matches(weather)
    assert "0.0 °C" in render(BASE, weather, NOW, True)["message"]
    assert "32.0 °F" in render(BASE, weather, NOW)["message"]
    gust = replace(station, attributes={"wind_speed_gust": 45}, measurement_units={"wind_speed_gust": "mph"})
    assert BASE.matches(replace(weather, record=gust))
    assert not BASE.matches(replace(weather, record=replace(gust, measurement_units={})))


def test_adapters():
    """A notification never includes an anonymous mutation callback."""
    data = {"message": "Message", "title": "Title"}
    domain, service, payload = _command("notify.mobile_app_phone", data, "token", True)
    assert domain == "notify" and service == "mobile_app_phone"
    assert payload["data"]["actions"][0]["authenticationRequired"]
    assert "udot-utah" in payload["data"]["url"]
    assert _command("notify.office", data, "key", False)[1] == "send_message"
    assert _command("script.udot_speaker", data, "key", False)[2] == data
    assert "notification_id" in _command(PERSISTENT, data, "key", False)[2]


@pytest.fixture
async def delivery(hass, monkeypatch):
    """Bind one synthetic entry and a fake destination to a real HA storage manager."""
    monkeypatch.setattr(engine.dt_util, "utcnow", lambda: NOW)
    await api.async_setup_notifications(hass)
    hub = hass.data[api._DELIVERY]
    data = SimpleNamespace(
        is_available=True,
        matches=(FIRST.record, SECOND.record),
        snapshot=SimpleNamespace(records=(FIRST.record, SECOND.record)),
    )
    runtime = SimpleNamespace(
        uses_metric=False,
        last_update_success=True,
        get_feed=lambda source: data if source == "events" else None,
    )
    entry = SimpleNamespace(entry_id="trip", options={}, runtime_data=runtime, async_on_unload=Mock())
    api.async_watch_scope(hass, entry)
    user = SimpleNamespace(is_active=True, is_admin=True, id=OWNER)
    monkeypatch.setattr(hass.auth, "async_get_user", AsyncMock(return_value=user))
    sent = []

    async def send(call):
        sent.append(dict(call.data))

    hass.services.async_register("script", "udot_speaker", send)
    hub.profiles[BASE.id] = replace(BASE, destination="script.udot_speaker")
    try:
        yield hub, sent, user
    finally:
        entry.async_on_unload.call_args.args[0]()


async def test_profiles_and_store(delivery):
    """Local profiles cannot be read or mutated by a different administrator."""
    hub, sent, _ = delivery

    async def request(op, **kw):
        if "profile_id" in kw:
            kw["revision"] = hub.profiles[kw["profile_id"]].revision
        return await api._request(hub, OWNER, {"op": op, **kw})

    draft = (await request("list"))["profiles"][0]
    assert not (await api._request(hub, "other", {"op": "list"}))["profiles"]
    assert "owner" not in draft and draft["muted_until"] == 0
    preview = await request("preview", profile=draft)
    assert preview["reason"] == "eligible" and len(preview["next_times"]) == 3
    assert not engine.next_times(replace(BASE, digest="11:00", start="15:00", end="16:00"), NOW)
    assert not sent
    with pytest.raises(ValueError):
        await request("test", profile=draft)
    assert (await request("test", profile=draft, confirm=True))["reason"] == "accepted"
    assert len(sent) == 1 and sent[0]["title"].startswith("Test")
    assert sent[0]["message"].startswith("Test")
    with pytest.raises(ValueError):
        await request("test", profile=draft, confirm=True)
    with pytest.raises(ValueError):
        await request("save", profile={**draft, "scopes": ["invalid"]})
    result = await request("save", profile=draft)
    assert result["saved_id"] == BASE.id
    assert result["profiles"][0]["revision"] == 2
    with pytest.raises(ValueError):
        await request("save", profile=draft)
    with pytest.raises(ValueError):
        await api._request(hub, "other", {"op": "delete", "profile_id": BASE.id})
    with pytest.raises(ValueError):
        await request("snooze", profile_id=BASE.id, incident="unknown")
    assert (await request("mute", profile_id=BASE.id))["profiles"][0]["muted_until"]
    assert hub.reason(BASE, FIRST, NOW) == "muted"
    await request("unmute", profile_id=BASE.id)
    key = FIRST.identity(BASE)
    hub._decision(BASE, "other", NOW.timestamp() - 2000, "eligible")
    assert not (await request("list"))["decisions"][0]["incident"]
    hub._decision(BASE, key, NOW.timestamp(), "eligible")
    token = (await request("list"))["decisions"][0]["incident"]
    await request("snooze", profile_id=BASE.id, incident=token)
    assert hub.reason(BASE, FIRST, NOW) == "snoozed"
    assert hub.reason(BASE, FIRST, NOW + timedelta(hours=1)) == "eligible"
    with pytest.raises(ValueError):
        await request("ack", profile_id=BASE.id, incident=token)
    hub._decision(BASE, key, NOW.timestamp(), "muted")
    token = (await request("list"))["decisions"][0]["incident"]
    await request("ack", profile_id=BASE.id, incident=token)
    with pytest.raises(ValueError):
        await request("invalid", profile_id=BASE.id)
    assert hub.reason(BASE, FIRST, NOW + timedelta(hours=1)) == "snoozed"
    other = Delivery(hub.hass)
    await other.load()
    hub.prune(NOW.timestamp())
    assert other.profiles == hub.profiles and other.ledger == hub.ledger
    assert hub.reason(BASE, SECOND, NOW) == "eligible"
    assert (await request("delete", profile_id=BASE.id))["profiles"] == []
    assert not hub.decisions
    fresh = await request("save", profile={"name": "New", "scopes": ["trip"]})
    assert fresh["saved_id"] == fresh["profiles"][0]["id"]
    assert not fresh["profiles"][0]["enabled"]
    for i in range(engine.MAX_PROFILES):
        hub.profiles[str(i)] = BASE
    with pytest.raises(ValueError):
        await request("save", profile={"name": "Too many", "scopes": ["trip"]})
    hub.profiles = {"local": BASE}
    await api.async_forget_scope(hub.hass, "unrelated")
    await api.async_forget_scope(hub.hass, "trip")
    assert not hub.profiles
    api.async_notify(hub.hass, "trip", "events", None, "added")


async def test_admin_only(delivery):
    """Check the actual WebSocket handler, including schema and stale revisions."""
    hub, _, admin = delivery
    cmd, schema = hub.hass.data["websocket_api"]["udot_utah/notifications"]
    msg = schema({"id": 1, "type": "udot_utah/notifications", "op": "list"})
    con = Mock()
    con.user = None
    with pytest.raises(Unauthorized):
        cmd(hub.hass, con, msg)
    con.user = admin
    cmd(hub.hass, con, msg)
    con.send_result.assert_called_once()
    cmd(hub.hass, con, {**msg, "op": "delete", "profile_id": "missing"})
    con.send_error.assert_called_once()


async def test_disable_unavailable_destination(delivery):
    """The owner can revoke the old subscription even if a script has vanished."""
    hub, _, _ = delivery
    hub.hass.services.async_remove("script", "udot_speaker")
    draft = api._listing(hub, OWNER)["profiles"][0]
    with pytest.raises(ValueError):
        await api._request(hub, OWNER, {"op": "save", "profile": draft})
    draft["enabled"] = False
    await api._request(hub, OWNER, {"op": "save", "profile": draft})
    assert not hub.profiles[BASE.id].enabled


async def test_delivery_isolated(delivery):
    """Competing reports remain independent of muted and inactive profiles."""
    hub, sent, user = delivery
    profile = hub.profiles[BASE.id]
    hub.receive(replace(FIRST, source="weatherstations", kind="added"), NOW)
    hub.profiles["off"] = replace(BASE, enabled=False, id="off")
    assert hub.reason(hub.profiles["off"], FIRST, NOW) == "disabled"
    assert hub.reason(replace(BASE, helper="input_boolean.awake"), FIRST, NOW) == "helper_off"
    api.async_notify(hub.hass, FIRST.scope, FIRST.source, FIRST.record, FIRST.kind, FIRST.phase, False)
    hub.receive(FIRST, NOW)
    assert hub.decisions[-1]["reason"] == "duplicate"
    hub.receive(replace(FIRST, kind="closure_updated"), NOW)
    assert hub.decisions[-1]["reason"] == "cooldown"
    # Model a pending destination even if HA's eager task already completed.
    hub.running.add(profile.destination)
    hub.receive(SECOND, NOW)
    hub._release(replace(profile, id="partner"), NOW)
    await hub.hass.async_block_till_done()
    hub.running.discard(profile.destination)
    assert len(sent) == 1 and "I-15" in sent[0]["message"]
    await hub.tick(NOW + timedelta(minutes=1))
    await hub.hass.async_block_till_done()
    assert len(sent) == 2 and "I-80" in sent[-1]["message"]
    user.is_active = False
    hub.receive(replace(FIRST, kind="closure_withdrawn"), NOW)
    await hub.hass.async_block_till_done()
    assert hub.decisions[-1]["reason"] == "revoked"
    hub.offer(profile, replace(FIRST, scope="missing"), NOW)
    hub.offer(profile, Fact("trip", "snowplows", replace(FIRST.record, source="snowplows"), "added"), NOW)
    assert hub.decisions[-1]["reason"] == "old_observation"
    hub.purge(profile.id)
    await hub._dispatch(profile, FIRST, "x", NOW)
    assert len(sent) == 2
    assert await hub.send(replace(profile, destination="notify.deleted"), {}, "id") == "target_missing"


async def test_errors_and_overflow(delivery, monkeypatch):
    """Bound state and never retry after ambiguous delivery outcomes."""
    hub, _, _ = delivery
    p = hub.profiles[BASE.id]
    for exc, reason in [(RuntimeError, "failed"), (TimeoutError, "uncertain")]:

        async def fail(_call, err=exc):
            raise err()

        hub.hass.services.async_register("script", "udot_speaker", fail)
        assert await hub.send(p, {}, "k") == reason
    monkeypatch.setattr(engine, "MAX_HOLDS", 0)
    hub.running.add(p.destination)
    hub.receive(FIRST, NOW)
    assert hub.decisions[-1]["reason"] == "overflow"
    hub.running.clear()
    await hub.tick(NOW)
    await hub.hass.async_block_till_done()
    hub.ledger = {str(i): NOW.timestamp() + 10 for i in range(4092)}
    hub.offer(p, FIRST, NOW)
    assert hub.decisions[-1]["reason"] == "capacity"
    hub.ledger = {str(i): NOW.timestamp() - 10 for i in range(4092)}
    hub.offer(p, FIRST, NOW)
    await hub.hass.async_block_till_done()
    hub.prune(NOW.timestamp() + engine.RETENTION + 1)
    assert not hub.decisions and not hub.ledger


async def test_schedule_and_holds(delivery):
    """Re-evaluate held incidents and respect quiet periods and scheduled digests."""
    hub, sent, _ = delivery
    p = replace(hub.profiles[BASE.id], quiet_start="11:00", quiet_end="13:00")
    hub.profiles[p.id] = p
    hub.receive(FIRST, NOW)
    await hub.tick(NOW)
    assert hub.holds
    hub.receive(replace(FIRST, kind="removed"), NOW)
    assert hub.holds
    # The report is back in the current snapshot by the end of quiet hours.
    hub._release(p, NOW + timedelta(hours=1))
    assert not hub.holds and not sent
    p = replace(p, digest="12:00", scopes=("trip", "missing"))
    hub._release(replace(p, only_changes=True), NOW, True)
    hub.profiles[p.id] = p
    await hub.tick(NOW)
    assert p.id + ":waiting" in hub.ledger
    await hub.tick(NOW + timedelta(hours=2))
    await hub.hass.async_block_till_done()
    assert p.id + ":waiting" not in hub.ledger
    assert not sent
    p = replace(p, quiet_start="00:00", quiet_end="00:00", id="new")
    hub.purge(BASE.id)
    hub.profiles = {p.id: p}
    hub.receive(SECOND, NOW)
    assert hub.decisions[-1]["reason"] == "digest"
    await hub.tick(NOW)
    await hub.hass.async_block_till_done()
    assert len(sent) == 1
    await hub.tick(NOW)
    await hub.hass.async_block_till_done()
    assert len(sent) == 1
    hub._release(replace(p, scopes=("missing",)), NOW, True)
    p = replace(p, digest="", cooldown=0)
    hub.profiles = {p.id: p}
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    feed.matches = (
        replace(
            FIRST.record,
            attributes={"start_date": NOW.timestamp() + 1800, "end_date": NOW.timestamp() + 2400},
        ),
    )
    await hub.tick(NOW)
    await hub.hass.async_block_till_done()
    assert "scheduled" in sent[-1]["title"].lower()
    assert not engine._upcoming("trip", feed.matches, 10, NOW)
    hub.profiles[p.id] = replace(p, roads="I-80")
    await hub.tick(NOW)
    assert len(sent) == 2
    hub.profiles[p.id] = replace(p, lead=0)
    await hub.tick(NOW)


@pytest.mark.parametrize(
    ("schedule", "due", "release"),
    [
        ({"digest": "23:00", "quiet_end": "06:00"}, NOW.replace(hour=23), NOW.replace(hour=6)),
        (
            {"departure": "00:10", "quiet_end": "00:01"},
            NOW.replace(hour=23, minute=55),
            NOW.replace(hour=0, minute=1),
        ),
    ],
)
async def test_overnight_hold_preserves_next_reminder(delivery, monkeypatch, schedule, due, release):
    """Releasing yesterday's reminder must leave tonight's scheduled slot available."""
    hub, sent, _ = delivery
    hub.profiles[BASE.id] = replace(BASE, quiet_start="22:00", **schedule)
    for day in range(2):
        evening = due + timedelta(days=day)
        morning = release + timedelta(days=day + 1)
        monkeypatch.setattr(engine.dt_util, "utcnow", lambda instant=evening: instant)
        await hub.tick(evening)
        await hub.hass.async_block_till_done()
        assert len(sent) == day
        monkeypatch.setattr(engine.dt_util, "utcnow", lambda instant=morning: instant)
        await hub.tick(morning)
        await hub.hass.async_block_till_done()
        assert len(sent) == day + 1


@pytest.mark.parametrize(
    "schedule",
    [
        {"quiet_mode": "suppress", "quiet_start": "11:00", "quiet_end": "12:01"},
        {"start": "12:01", "end": "13:00"},
    ],
)
async def test_suppressed_digest_cannot_wait_for_burst_slot(delivery, monkeypatch, schedule):
    """Another profile's recent delivery cannot turn suppression into a delayed send."""
    hub, sent, _ = delivery
    hub.profiles[BASE.id] = replace(BASE, digest="12:00", burst=1, **schedule)
    hub.profiles["other"] = replace(BASE, id="other")
    hub.reservations["other"] = [(NOW - timedelta(minutes=9)).timestamp()]
    await hub.tick(NOW)
    await hub.hass.async_block_till_done()
    later = NOW + timedelta(minutes=1)
    monkeypatch.setattr(engine.dt_util, "utcnow", lambda: later)
    await hub.tick(later)
    await hub.hass.async_block_till_done()
    assert not sent


@pytest.mark.parametrize(("major", "minor"), [(2, 1), (1, 2)])
async def test_keep_newer_profile_store(hass, major, minor):
    """A downgrade cannot enable rules, interpret a new field or overwrite future data."""
    future = engine.Store(hass, major, "udot_utah.notifications", minor_version=minor)
    await future.async_save({"unknown_protection": True})
    read = Path(future.path).read_bytes
    before = await hass.async_add_executor_job(read)
    await api.async_setup_notifications(hass)
    assert api._DELIVERY not in hass.data
    await api.async_forget_scope(hass, "retired")
    assert await hass.async_add_executor_job(read) == before


async def test_storage_and_scope_safety(hass, monkeypatch):
    """Private storage failure disables only notifications. Multiple scopes share a clock."""
    monkeypatch.setattr(Delivery, "load", AsyncMock(side_effect=ValueError()))
    await api.async_setup_notifications(hass)
    assert api._DELIVERY not in hass.data
    entry = SimpleNamespace(entry_id="other", async_on_unload=Mock())
    api.async_watch_scope(hass, entry)
    await api.async_forget_scope(hass, "other")
    hass.data[api._DELIVERY] = Delivery(hass)
    second = SimpleNamespace(entry_id="another", async_on_unload=Mock())
    api.async_watch_scope(hass, entry)
    api.async_watch_scope(hass, second)
    entry.async_on_unload.call_args.args[0]()
    second.async_on_unload.call_args.args[0]()


async def test_revoke_during_dispatch(delivery, monkeypatch):
    """Unloading a scope or deleting a rule while an async task runs invalidates it."""
    hub, _, _ = delivery
    p = hub.profiles[BASE.id]

    def revoke(*args):
        hub.purge(p.id)
        return "accepted"

    monkeypatch.setattr(hub, "send", AsyncMock(side_effect=revoke))
    await hub._dispatch(p, FIRST, "token", NOW)
    assert not hub.decisions
    hub.profiles[p.id] = p
    monkeypatch.setattr(hub.hass, "async_add_executor_job", AsyncMock(side_effect=revoke))
    await hub.tick(NOW)
    assert not hub.decisions


async def test_deferred_changes(delivery):
    """Do not announce an old outage, stale plow position or superseded schedule."""
    hub, sent, _ = delivery
    p = hub.profiles[BASE.id]
    current = hub.entries["trip"].runtime_data.get_feed("events")
    assert hub._current(replace(FIRST, scope="gone"), NOW, {}) is None
    failure = Fact("trip", "events", None, "feed_failed")
    restored = replace(failure, kind="feed_recovered")
    assert hub._current(failure, NOW, {}) is None
    assert hub._current(restored, NOW, {}) == restored
    current.is_available = False
    assert hub._current(failure, NOW, {}) == failure
    assert hub._current(restored, NOW, {}) is None
    hub._release(p, NOW, True)
    await hub.hass.async_block_till_done()
    assert "unavailable" in sent[0]["message"]
    current.is_available = True
    for kind in ("starting_soon", "window_started"):
        assert hub._current(replace(FIRST, kind=kind), NOW, {}) is None
    station = replace(FIRST.record, source="weatherstations")
    runtime = hub.entries["trip"].runtime_data
    runtime.get_feed = lambda _: SimpleNamespace(matches=(station,), is_available=True)
    assert hub._current(Fact("trip", "weatherstations", station, "added"), NOW, {}) is None
    runtime.get_feed = lambda _: current
    hub.running.add(p.destination)
    hub.receive(FIRST, NOW)
    hub.receive(SECOND, NOW)
    hub.running.clear()
    await hub.tick(NOW + timedelta(minutes=20))
    await hub.hass.async_block_till_done()
    assert "Reported closures 2" in sent[-1]["message"]


@pytest.mark.parametrize(
    ("kind", "title"), [("removed", "Report removed by UDOT"), ("left_scope", "Report left this route")]
)
async def test_deferred_disappearance(delivery, kind, title):
    """Distinguish a retired report from one still published beyond this trip."""
    hub, sent, _ = delivery
    p = hub.profiles[BASE.id]
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    fact = replace(FIRST, kind=kind)
    hub.running.add(p.destination)
    hub.receive(fact, NOW)
    assert hub.holds
    hub.running.clear()
    assert hub._current(fact, NOW, {}) is None
    feed.matches = (SECOND.record,)
    feed.snapshot.records = feed.matches if kind == "left_scope" else (FIRST.record, SECOND.record)
    assert hub._current(fact, NOW, {}) is None
    feed.snapshot.records = feed.matches if kind == "removed" else (FIRST.record, SECOND.record)
    await hub.tick(NOW)
    await hub.hass.async_block_till_done()
    assert not hub.holds and len(sent) == 1
    assert sent[0]["title"] == title and "Reopening unconfirmed" in sent[0]["message"]


@pytest.mark.parametrize("left_first", [False, True])
async def test_grouped_closure_remains_on_another_trip(delivery, monkeypatch, left_first):
    """Leaving one trip cannot cancel the other trip's held closure or its recovery copy."""
    hub, sent, _ = delivery
    p = replace(
        BASE,
        scopes=("trip", "other"),
        triggers=("closure",),
        recover=True,
        quiet_start="11:00",
        quiet_end="12:01",
    )
    hub.profiles[p.id] = p
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    feed.baseline = {r.identifier: r for r in feed.matches}
    other = SimpleNamespace(is_available=True, matches=(), baseline={}, snapshot=feed.snapshot)
    runtime = SimpleNamespace(last_update_success=True, uses_metric=False, get_feed={"events": other}.get)
    hub.entries["other"] = SimpleNamespace(entry_id="other", options={}, runtime_data=runtime)
    update = replace(FIRST, kind="closure_updated")
    left = replace(FIRST, scope="other", kind="left_scope")
    for fact in (left, update) if left_first else (update, left):
        hub.receive(fact, NOW)
        await hub.hass.async_block_till_done()
    key = f"{p.id}:{update.identity(p)}"
    assert hub.holds[key][0] == update and hub.pending[key].scope == "trip"
    later = NOW + timedelta(minutes=1)
    monkeypatch.setattr(engine.dt_util, "utcnow", lambda: later)
    await hub.tick(later)
    await hub.hass.async_block_till_done()
    assert len(sent) == 1 and sent[0]["title"] == "Full closure updated"


async def test_recheck_after_auth(delivery, monkeypatch):
    """A superseding snapshot can arrive after reservation, before a service call."""
    hub, sent, user = delivery
    runtime = hub.entries["trip"].runtime_data
    feed = runtime.get_feed("events")

    async def withdrawn(_owner):
        feed.matches = ()
        return user

    monkeypatch.setattr(hub.hass.auth, "async_get_user", withdrawn)
    hub.receive(FIRST, NOW)
    await hub.hass.async_block_till_done()
    assert not sent and hub.decisions[-1]["reason"] == "superseded"
    assert not hub.reservations[BASE.id]
    assert hub.evaluate(hub.profiles[BASE.id], FIRST, NOW) == "eligible"
    current = replace(
        FIRST.record, attributes={"start_date": NOW.timestamp() - 10, "end_date": NOW.timestamp() + 80}
    )
    feed.matches = (current,)
    assert hub._current(replace(FIRST, kind="window_ended", record=current), NOW, {}) is None
    runtime.last_update_success = False
    assert hub._current(replace(FIRST, record=current), NOW, {}) is None


async def test_weather_and_burst(delivery):
    """Timestamp-only updates are silent. Suppressions cannot evict burst reservations."""
    hub, sent, _ = delivery
    p = replace(BASE, burst=1, cooldown=0)
    hub.profiles[p.id] = p
    station = replace(
        FIRST.record,
        source="weatherstations",
        attributes={"surface_temp": 32, "last_updated": int(NOW.timestamp())},
        measurement_units={"surface_temp": "°F"},
    )
    fact = Fact("trip", "weatherstations", station, "updated")
    hub.entries["trip"].runtime_data.get_feed = lambda _: SimpleNamespace(
        matches=(station,), is_available=True
    )
    hub.receive(fact, NOW)
    await hub.hass.async_block_till_done()
    assert len(sent) == 1
    for _ in range(engine.MAX_HISTORY + 1):
        hub.receive(fact, NOW + timedelta(minutes=1))
    assert hub.decisions[-1]["reason"] == "unchanged"
    hub.receive(replace(fact, kind="stale"), NOW + timedelta(minutes=1))
    assert hub.decisions[-1]["reason"] == "queued" and not hub.readings
    await hub.tick(NOW)
    assert not engine.next_times(
        replace(BASE, days=(4,), quiet_start="00:01", quiet_end="00:00", digest="13:20"), NOW
    )


def test_trip_summary_controls():
    """Reject arbitrary action links, invalid clocks, and out-of-range wake times."""
    for bad in (
        {"mobile_buttons": "https://invalid.example"},
        {"departure": "25:00"},
        {"departure_lead": 181},
        {"presence": "sensor.key"},
        {"presence_mode": "always"},
        {"digest_day": -1},
        {"digest_day": 8},
        {"escalation": "override"},
        {"recover": "yes"},
    ):
        with pytest.raises(ValueError):
            replace(BASE, **bad)
    for buttons in ("travel", "controls", "controls_camera", "controls_route"):
        data = _command("notify.mobile_app_phone", {}, "key", False, buttons, "review-id")[2]["data"]
        links = data["actions"]
        assert all(item["authenticationRequired"] and item["action"] == "URI" for item in links)
        assert len(links) <= 3 and all(item["uri"].startswith("/udot-utah?") for item in links)
        if buttons == "travel":
            assert "cameras=1" in str(links) and "routes=1" in str(links)
        else:
            assert "#review=review-id&intent=snooze" in str(links)
            assert "#review=review-id&intent=ack" in str(links)
    missing = replace(FIRST.record, attributes={})
    rows = [("Morning", (missing, FIRST.record)), ("Evening", None)] * 4
    text = engine.digest_text(BASE, rows, 1, False)
    assert "Morning" not in text and "Trip 2" in text and "Some flags unknown" in text and "+2 trips" in text
    text = engine.digest_text(replace(BASE, language="es", trip_names=True), rows, 2, True)
    assert "Morning" in text and "sin datos" in text and "Cierres reportados 1" in text
    assert replace(BASE, departure="00:10").reminder_time == "23:55"
    assert engine.Pending.capture(replace(FIRST, kind="removed"), 1, 10) is None


async def test_departure_windows(delivery):
    """Time the pre-departure briefing and scope priority without changing other schedules."""
    hub, sent, _ = delivery
    assert not api.upcoming_departure(SimpleNamespace(data={}), "trip", NOW)
    assert not api.upcoming_departure(hub.hass, "trip", NOW)
    p = replace(BASE, departure="12:15", trip_names=True, scopes=("trip", "other"))
    hub.profiles[p.id] = p
    hub.entries["trip"].title = "Morning trip"
    assert not api.upcoming_departure(hub.hass, "trip", NOW - timedelta(seconds=61))
    assert api.upcoming_departure(hub.hass, "trip", NOW - timedelta(seconds=60))
    assert api.upcoming_departure(hub.hass, "trip", NOW)
    assert not api.upcoming_departure(hub.hass, "other-trip", NOW)
    assert engine.next_times(p, NOW - timedelta(minutes=1))[0] == "2027-01-04 12:00 UTC"
    for _ in range(2):
        await hub.tick(NOW)
        await hub.hass.async_block_till_done()
    assert len(sent) == 1 and "Morning trip" in sent[0]["message"] and "unavailable" in sent[0]["message"]
    weekly = replace(BASE, digest="12:00", digest_day=1)
    assert engine.next_times(weekly, NOW)[0].startswith("2027-01-05")
    hub._digest(weekly, NOW)
    assert not any(":digest:" in key for key in hub.ledger)


async def test_presence_and_escalation(delivery):
    """Changing from unknown never triggers a synthetic arrival or departure."""
    hub, sent, _ = delivery
    p = replace(BASE, presence="person.traveler", presence_mode="arrival")
    hub.profiles[p.id] = p
    assert hub.reason(p, FIRST, NOW) == "presence"
    await hub.tick(NOW)
    for state in ("home", "not_home", "home", "home"):
        hub.hass.states.async_set(p.presence, state)
        await hub.tick(NOW)
        await hub.hass.async_block_till_done()
    assert len(sent) == 1 and sent[0]["title"] == "Trip summary"
    hub.hass.states.async_set(p.presence, "unavailable")
    assert hub.reason(p, SECOND, NOW) == "presence"
    p = replace(BASE, roads="I-80", digest="14:00")
    hub.profiles[p.id] = p
    hub.receive(FIRST, NOW)
    assert hub.decisions[-1]["reason"] == "filtered"
    assert hub.evaluate(p, SECOND, NOW) == "digest"
    assert hub.evaluate(replace(p, escalation="immediate"), SECOND, NOW) == "eligible"
    hub.ledger[f"{p.id}:{SECOND.identity(p)}"] = NOW.timestamp() + 60
    assert hub.evaluate(replace(p, escalation="cooldown"), SECOND, NOW) == "cooldown"


async def test_recovery_after_restart(delivery):
    """Reload through the real storage API and remove reservations before delivery."""
    hub, sent, _ = delivery
    p = replace(BASE, recover=True)
    hub.profiles[p.id] = p
    hub.running.add(p.destination)
    hub.receive(FIRST, NOW)
    hub.receive(SECOND, NOW)
    await hub.hass.async_block_till_done()
    assert len(hub.pending) == 2
    snapshot = hub.snapshot()
    for sensitive in ("I-15", FIRST.record.identifier, "Exit 282"):
        assert sensitive not in str(snapshot["pending"])
    await hub.store.async_save(snapshot)
    restarted = Delivery(hub.hass)
    await restarted.load()
    restarted.entries = hub.entries
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    feed.snapshot.last_success = NOW - timedelta(minutes=30)
    await restarted.tick(NOW)
    assert not sent and len(restarted.pending) == 2
    feed.snapshot.last_success = NOW
    feed.matches = (FIRST.record, replace(SECOND.record, title="Different"))
    await restarted.tick(NOW)
    await hub.hass.async_block_till_done()
    assert len(sent) == 1 and "I-15" in sent[0]["message"] and not restarted.pending
    assert any(row["reason"] == "restored" for row in restarted.decisions)
    again = Delivery(hub.hass)
    await again.load()
    assert not again.pending
    assert again.ledger.get(f"{p.id}:{FIRST.identity(p)}")


def test_recovery_ignores_mapping_order():
    """Provider JSON key ordering can change without changing any reported values."""
    restriction = {"project_id": "123", "comment": "Work"}
    fields = {"is_full_closure": True, "traffic_restrictions": [restriction]}
    fact = replace(FIRST, record=replace(FIRST.record, attributes=fields))
    pending = engine.Pending.capture(fact, BASE.revision, NOW.timestamp() + 60)
    reordered = {"traffic_restrictions": [dict(reversed(restriction.items()))], "is_full_closure": True}
    current = replace(fact.record, attributes=reordered)
    assert current == fact.record
    assert engine.match_pending((current,), {"key": pending})["key"].record == current
    changed = replace(current, attributes={**reordered, "is_full_closure": False})
    assert not engine.match_pending((changed,), {"key": pending})


async def test_recovery_conflicts(delivery, monkeypatch):
    """A stale worker cannot recreate a canceled or superseded request."""
    hub, sent, _ = delivery
    p = replace(BASE, recover=True)
    hub.profiles[p.id] = p
    hub.running.add(p.destination)
    hub.receive(FIRST, NOW)
    await hub.hass.async_block_till_done()
    hub.holds.clear()
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    feed.snapshot.last_success = NOW
    entry = hub.entries["trip"]
    with monkeypatch.context() as scoped:

        async def change_scope(*_args):
            hub.entries.clear()
            return {}

        scoped.setattr(hub.hass, "async_add_executor_job", change_scope)
        await hub._restore(NOW)
        assert hub.pending and not hub.holds
        hub.entries["trip"] = entry

        async def cancel(*_args):
            hub.pending.clear()
            return {}

        scoped.setattr(hub.hass, "async_add_executor_job", cancel)
        await hub._restore(NOW)
        assert not hub.pending and not hub.holds
    monkeypatch.setattr(hub.store, "async_save", AsyncMock(side_effect=OSError()))
    await hub._dispatch(p, FIRST, "incident", NOW)
    assert hub.decisions[-1]["reason"] == "storage_failed" and not sent


async def test_digest_authorization_window(delivery, monkeypatch):
    """Fresh authorization does not validate an old report or a removed profile."""
    hub, sent, user = delivery
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    summary = Fact("trip", "digest", None, "digest", changes=(FIRST,))
    assert await hub._summary(replace(BASE, style="private"), summary, NOW) == summary

    async def withdraw(_owner):
        feed.matches = ()
        return user

    with monkeypatch.context() as scoped:
        scoped.setattr(hub.hass.auth, "async_get_user", withdraw)
        await hub._dispatch(BASE, summary, "incident", NOW)
        assert not sent and hub.decisions[-1]["reason"] == "superseded"
        feed.matches = (FIRST.record,)

    async def reroute(*_args):
        feed.matches = ()
        return "outdated"

    monkeypatch.setattr(hub.hass, "async_add_executor_job", reroute)
    await hub._dispatch(BASE, summary, "incident", NOW)
    assert not sent

    async def pause(*_args):
        hub.ledger[BASE.id + ":mute"] = NOW.timestamp() + 600
        return "muted"

    monkeypatch.setattr(hub.hass, "async_add_executor_job", pause)
    await hub._dispatch(BASE, replace(summary, changes=()), "incident", NOW)
    assert not sent and hub.decisions[-1]["reason"] == "muted"
    hub.ledger.clear()

    async def revoke(*_args):
        hub.purge(BASE.id)
        return "revoked"

    monkeypatch.setattr(hub.hass, "async_add_executor_job", revoke)
    await hub._dispatch(BASE, replace(summary, changes=()), "incident", NOW)
    assert not sent and not hub.decisions


async def test_digest_rechecks_alerts_during_render(delivery, monkeypatch):
    """An alert can disappear while the traffic event totals remain unchanged."""
    hub, _, _ = delivery
    runtime = hub.entries["trip"].runtime_data
    record = replace(FIRST.record, source="alerts", attributes={"high_importance": True})
    alerts = SimpleNamespace(is_available=True, matches=(record,))
    runtime.get_feed = {"events": runtime.get_feed("events"), "alerts": alerts}.get
    alert = Fact("trip", "alerts", record, "added")
    summary = Fact("trip", "digest", None, "digest", changes=(FIRST, alert))

    async def withdraw(job, *args):
        assert job is engine.digest_text
        text = job(*args)
        assert "2 changes" in text
        alerts.matches = ()
        return text

    monkeypatch.setattr(hub.hass, "async_add_executor_job", withdraw)
    assert await hub._summary(BASE, summary, NOW) is None
    assert not alerts.matches


async def test_departure_crosses_midnight(delivery, monkeypatch):
    """A Monday departure can wake a Sunday reminder, subject to actual quiet hours."""
    hub, sent, _ = delivery
    reminder = NOW - timedelta(hours=12, minutes=5)
    p = replace(BASE, departure="00:10", days=(0,))
    hub.profiles[p.id] = p
    assert p.permitted(reminder) == "outside_schedule"
    assert p.permitted(reminder, departure=True) == "eligible"
    assert p.permitted(reminder + timedelta(minutes=6), departure=True) == "eligible"
    assert api.upcoming_departure(hub.hass, "trip", reminder)
    assert not api.upcoming_departure(hub.hass, "trip", reminder + timedelta(days=1))
    assert engine.next_times(p, reminder - timedelta(minutes=1))[0] == "2027-01-03 23:55 UTC"
    monkeypatch.setattr(engine.dt_util, "utcnow", lambda: reminder)
    await hub.tick(reminder)
    await hub.hass.async_block_till_done()
    assert len(sent) == 1
    hub.profiles[p.id] = replace(p, quiet_start="22:00", quiet_end="06:00")
    assert not api.upcoming_departure(hub.hass, "trip", reminder)


async def test_dst_spring_and_fall(delivery, monkeypatch):
    """Skip a nonexistent local minute once, and never duplicate a repeated one."""
    hub, sent, _ = delivery
    spring = datetime(2027, 3, 14, 9, tzinfo=UTC)
    fall = datetime(2027, 11, 7, 7, 30, tzinfo=UTC)
    for point, clock in ((spring, "02:30"), (fall, "01:30")):
        p = replace(BASE, digest=clock, timezone="America/Denver")
        hub.profiles[p.id] = p
        before = point - timedelta(minutes=1)
        assert engine.next_times(p, before)[0] == engine._local(p, point).strftime("%Y-%m-%d %H:%M %Z")
        monkeypatch.setattr(engine.dt_util, "utcnow", lambda instant=point: instant)
        await hub.tick(before)
        await hub.tick(point)
        await hub.hass.async_block_till_done()
    assert len(sent) == 2
    second = fall + timedelta(hours=1)
    assert engine._local(p, second).fold == 1
    monkeypatch.setattr(engine.dt_util, "utcnow", lambda: second)
    await hub.tick(second)
    await hub.hass.async_block_till_done()
    assert len(sent) == 2


async def test_pending_draft_changes(delivery):
    """A completed worker cannot bring back a removed notice. Edits revoke old controls."""
    hub, _, _ = delivery
    profile = replace(BASE, recover=True)
    hub.profiles[profile.id] = profile
    key = FIRST.identity(profile)
    await hub._checkpoint(profile, f"{profile.id}:{key}", FIRST, NOW.timestamp() + 5)
    assert not hub.pending
    hub._decision(profile, key, NOW.timestamp(), "accepted")
    result = api._listing(hub, OWNER)
    old = result["decisions"][0]["incident"]
    other = replace(profile, id="another")
    hub._decision(other, "another", NOW.timestamp(), "accepted")
    await api._request(hub, OWNER, {"op": "save", "profile": result["profiles"][0]})
    assert hub.decisions[-1]["action"]
    with pytest.raises(ValueError, match="Expired action"):
        await api._request(
            hub, OWNER, {"op": "ack", "profile_id": profile.id, "revision": 2, "incident": old}
        )
    info = _command("notify.mobile_app_demo", {}, "key", True, "travel", "", "sensitive-id")[2]["data"]
    assert "#trip=" in str(info) and "sensitive-id" not in str(info)


async def test_held_urgent_reports(delivery):
    """A busy phone can delay an escalation without holding it for the daily digest."""
    hub, sent, _ = delivery
    p = replace(BASE, digest="17:00", escalation="immediate", quiet_start="11:00", quiet_end="13:00")
    hub.profiles[p.id] = p
    hub.receive(FIRST, NOW)
    hub._release(p, NOW)
    assert hub.holds and not sent
    p = replace(p, quiet_start="00:00", quiet_end="00:00")
    hub.profiles[p.id] = p
    hub.receive(replace(SECOND, kind="updated"), NOW)
    await hub.tick(NOW)
    await hub.hass.async_block_till_done()
    assert len(sent) == 1 and "I-15" in sent[0]["message"]
    assert list(hub.holds.values())[0][0].record == SECOND.record


async def test_quiet_presence_cancellation(delivery):
    """Departure through a quiet period must not send a briefing after returning home."""
    hub, sent, _ = delivery
    p = replace(
        BASE, presence="person.driver", presence_mode="departure", quiet_start="11:00", quiet_end="13:00"
    )
    hub.profiles[p.id] = p
    for state in ("home", "not_home", "home"):
        hub.hass.states.async_set(p.presence, state)
        await hub.tick(NOW)
        assert bool(hub.arrivals) == (state == "not_home")
    assert not sent


async def test_digest_cannot_snooze_other_incidents(delivery):
    """A summary has no single incident to acknowledge, even with an older saved control."""
    hub, sent, _ = delivery
    summary = Fact("trip", "digest", None, "digest", changes=(FIRST, SECOND))
    hub.offer(BASE, summary, NOW)
    await hub.hass.async_block_till_done()
    assert len(sent) == 1
    assert all(row["action"] == "" for row in hub.decisions)
    hub.decisions[-1]["action"] = "old-summary-control"
    assert not api._listing(hub, OWNER)["decisions"][0]["incident"]
    for op in ("ack", "snooze"):
        with pytest.raises(ValueError, match="Expired action"):
            await api._request(
                hub,
                OWNER,
                {"op": op, "profile_id": BASE.id, "revision": 1, "incident": "old-summary-control"},
            )
    hub.ledger[f"{BASE.id}:snooze:{summary.identity(BASE)}"] = NOW.timestamp() + 86400
    assert hub.reason(BASE, summary, NOW) == "eligible"


async def test_suppressed_arrival_during_busy_delivery(delivery, monkeypatch):
    """An arrival suppressed at the time cannot surface when the phone is idle."""
    hub, sent, _ = delivery
    p = replace(
        BASE,
        presence="person.driver",
        presence_mode="arrival",
        quiet_start="11:00",
        quiet_end="12:01",
        quiet_mode="suppress",
    )
    hub.profiles[p.id] = p
    hub.running.add(p.destination)
    for state in ("not_home", "home"):
        hub.hass.states.async_set(p.presence, state)
        await hub.tick(NOW)
    assert not hub.arrivals
    hub.running.clear()
    later = NOW + timedelta(minutes=1)
    monkeypatch.setattr(engine.dt_util, "utcnow", lambda: later)
    await hub.tick(later)
    await hub.hass.async_block_till_done()
    assert not sent


async def test_independent_groups_share_only_the_destination_limit(delivery):
    """A previous grouped send cannot suppress fresh incidents during its cooldown."""
    hub, sent, _ = delivery
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    for batch in range(2):
        records = tuple(replace(FIRST.record, identifier=f"event-{batch}-{n}") for n in range(2))
        feed.matches = records
        hub.running.add(BASE.destination)
        for record in records:
            hub.receive(replace(FIRST, record=record), NOW)
        hub.running.clear()
        await hub.tick(NOW + timedelta(minutes=batch))
        await hub.hass.async_block_till_done()
    assert len(sent) == 2 and all("Reported closures 2" in item["message"] for item in sent)
    assert len(hub.reservations[BASE.id]) == 2


@pytest.mark.parametrize("restart", [False, True])
async def test_grouped_remaining_trip_needs_no_update(delivery, restart):
    """When A leaves, a complete unchanged B is enough to verify the same closure."""
    hub, sent, _ = delivery
    p = replace(BASE, scopes=("trip", "other"), recover=True)
    hub.profiles[p.id] = p
    hub.running.add(p.destination)
    hub.receive(FIRST, NOW)
    await hub.hass.async_block_till_done()
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    feed.matches = ()
    feed.snapshot.last_success = NOW
    other = SimpleNamespace(
        is_available=True,
        matches=(FIRST.record,),
        baseline={FIRST.record.identifier: FIRST.record},
        snapshot=feed.snapshot,
    )
    runtime = SimpleNamespace(last_update_success=True, uses_metric=False, get_feed={"events": other}.get)
    hub.entries["other"] = SimpleNamespace(entry_id="other", options={}, runtime_data=runtime)
    hub.receive(replace(FIRST, kind="left_scope"), NOW)
    if restart:
        await hub.store.async_save(hub.snapshot())
        updated = Delivery(hub.hass)
        await updated.load()
        updated.entries = hub.entries
        hub = updated
    hub.running.clear()
    await hub.tick(NOW)
    await hub.hass.async_block_till_done()
    assert len(sent) == 1 and "I-15" in sent[0]["message"]


async def test_departure_expires_even_if_tick_woke_late(delivery, monkeypatch):
    hub, sent, _ = delivery
    p = replace(BASE, departure="07:30")
    hub.profiles[p.id] = p
    departure = NOW.replace(hour=7, minute=30)
    hub.running.add(p.destination)
    await hub.tick(departure - timedelta(minutes=16))
    await hub.tick(departure - timedelta(minutes=14))
    assert hub.ledger[p.id + ":leaving"] == departure.timestamp()
    hub.running.clear()
    monkeypatch.setattr(engine.dt_util, "utcnow", lambda: departure)
    await hub.tick(departure)
    await hub.hass.async_block_till_done()
    assert not sent


def test_morning_interval_does_not_use_evening_times():
    rec = replace(
        FIRST.record,
        attributes={
            "traffic_restrictions": [
                {
                    "start_date": NOW.replace(hour=h).timestamp(),
                    "end_date": NOW.replace(hour=h + 1).timestamp(),
                }
                for h in (6, 18)
            ]
        },
    )
    fact = replace(FIRST, record=rec, kind="window_ended")
    text = render(BASE, fact, NOW.replace(hour=7))["message"]
    assert "06:00" in text and "07:00" in text and "18:00" not in text


async def test_control_write_is_transactional(delivery, monkeypatch):
    hub, _, _ = delivery
    draft = api._listing(hub, OWNER)["profiles"][0]
    await api._request(hub, OWNER, {"op": "save", "profile": draft})
    for op in ("delete", "mute", "unmute"):
        with pytest.raises(ValueError):
            await api._request(hub, OWNER, {"op": op, "profile_id": BASE.id, "revision": 1})
    snapshot = hub.snapshot()
    monkeypatch.setattr(hub.store, "async_save", AsyncMock(side_effect=OSError()))
    for op in ("mute", "unmute", "delete"):
        with pytest.raises(OSError):
            await api._request(hub, OWNER, {"op": op, "profile_id": BASE.id, "revision": 2})
        assert hub.snapshot() == snapshot
        import json

        assert await hub.store.async_load() == json.loads(json.dumps(snapshot))


async def test_dry_runs_cover_all_categories_without_side_effects(delivery, monkeypatch):
    """A hypothetical enabled rule can use another trip's units but never reserve a delivery."""
    hub, sent, _ = delivery
    hub.entries["trip"].runtime_data.uses_metric = True
    draft = api._listing(hub, OWNER)["profiles"][0]
    draft.update(enabled=False, fields=["road", "impact", "forecast_reason", "lanes", "window"])
    snapshot = hub.snapshot()
    monkeypatch.setattr(hub.store, "async_save", AsyncMock(side_effect=AssertionError("Unexpected write")))
    monkeypatch.setattr(hub.store, "async_delay_save", Mock(side_effect=AssertionError("Unexpected write")))

    async def simulate(scenario, **settings):
        return await api._request(
            hub,
            OWNER,
            {
                "op": "preview",
                "profile": {**draft, **settings},
                "scenario": scenario,
                "when": "2027-01-04T05:45",
            },
        )

    categories = set()
    for scenario in (
        "first",
        "second",
        "edited",
        "removed",
        "schedule",
        "soon",
        "start",
        "end",
        "alert",
        "priority",
        "weather",
        "stale",
        "plow",
        "forecast",
        "sign",
        "lost",
        "recovered",
    ):
        categories.add(sample(scenario, NOW).category)
        preview = await simulate(scenario)
        assert preview["hypothetical"] and preview["reason"] == "eligible"
        assert preview["views"]["voice"]["message"].endswith(".")
    assert categories == set(TRIGGERS)
    assert "Snow" in (await simulate("forecast"))["message"]
    assert "°C" in (await simulate("weather"))["message"]
    assert (await simulate("first", roads="US-89"))["filter"] == "roads"
    assert (await simulate("weather", consecutive_weather=True))["reason"] == "awaiting_weather"
    assert (await simulate("weather", presence="person.commuter"))["reason"] == "unknown_condition"
    assert (await simulate("weather", quiet_start="22:00", quiet_end="06:00"))["until"] == NOW.replace(
        hour=6
    ).timestamp()
    assert (await simulate("weather", quiet_start="22:00", quiet_end="07:00"))["reason"] == "expired"
    assert (await simulate("weather", quiet_start="22:00", quiet_end="07:00", quiet_mode="suppress"))[
        "reason"
    ] == "quiet_suppress"
    assert (await simulate("first", digest="07:00", digest_day=5))["reason"] == "expired"
    assert (await simulate("first", digest="07:00", digest_day=0))["until"] == NOW.replace(hour=7).timestamp()
    assert (await simulate("first", style="private"))["views"].keys() == {"private"}
    assert (await simulate("first", departure="07:00"))["next_departure"] == NOW.replace(hour=7).timestamp()
    with pytest.raises(ValueError):
        await api._request(hub, OWNER, {"op": "preview", "profile": draft, "scope": "other"})
    assert not sent and hub.snapshot() == snapshot and not hub.holds and not hub.weather


def test_weather_boundaries_and_deduplication():
    """Canonical comparisons retain the original US precision after metric previews."""
    for key, unit, limit, offset in (
        ("surface_temp", "°F", 32, 0.001),
        ("visibility", "mi", 1, 0.001),
        ("wind_gust", "mph", 45, -0.001),
    ):
        for delta in (0, offset, -offset):
            item = replace(
                FIRST.record,
                source="weatherstations",
                attributes={key: limit + delta},
                measurement_units={key: unit},
            )
            assert BASE.matches(Fact("trip", item.source, item, "updated")) is (delta != offset)
    weather = sample("weather", NOW)
    series = (FIRST, replace(FIRST, scope="other"), SECOND, weather, sample("end", NOW), sample("start", NOW))
    result = engine.digest_text(BASE, [("A", ()), ("B", ())], len(series), False, series, (0, 3600), NOW)
    assert "5 changes" in result and "+2" in result and "Feed late" in result and result.count("I-15") == 2
    assert result.index("Full closure reported") < result.index("Weather threshold")


async def test_consecutive_weather_requires_distinct_recent_observations(delivery):
    hub, sent, _ = delivery
    p = replace(BASE, consecutive_weather=True, triggers=("weather",))
    hub.profiles[p.id] = p
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    hub.entries["trip"].runtime_data.get_feed = {"weatherstations": feed}.get
    a = replace(sample("weather", NOW), scope="trip")
    b = replace(sample("weather", NOW + timedelta(minutes=1)), scope="trip")
    feed.matches = (b.record,)
    hub.receive(a, NOW)
    hub.receive(a, NOW)
    hub.receive(Fact("trip", "weatherstations", None, "feed_failed"), NOW)
    assert not hub.weather
    hub.receive(a, NOW)
    hub.receive(replace(b, after_gap=True), NOW)
    hub.receive(replace(a, record=replace(a.record, attributes={"surface_temp": 50})), NOW)
    assert not hub.weather and not sent
    hub.receive(a, NOW)
    hub.receive(b, NOW)
    await hub.hass.async_block_till_done()
    assert len(sent) == 1 and hub.decisions[-1]["reason"] == "accepted"
    hub.receive(replace(a, kind="stale"), NOW)
    assert not hub.weather


async def test_digest_departure_arrival_and_hold_coalesce(delivery):
    hub, sent, _ = delivery
    p = replace(BASE, digest="12:00", departure="12:15", presence="person.traveler", presence_mode="arrival")
    hub.profiles[p.id] = p
    hub.hass.states.async_set(p.presence, "home")
    hub.presence[p.id] = False
    hub.receive(FIRST, NOW)
    await hub.tick(NOW)
    await hub.hass.async_block_till_done()
    await hub.tick(NOW + timedelta(minutes=1))
    await hub.hass.async_block_till_done()
    assert len(sent) == 1 and "Full closure reported" in sent[0]["message"]
    assert not hub.holds and not hub.arrivals


async def test_explicit_intervals_survive_recovery(delivery):
    hub, _, _ = delivery
    p = replace(BASE, recover=True)
    hub.profiles[p.id] = p
    f = replace(sample("start", NOW), scope="trip")
    other = replace(f, window=(NOW, NOW + timedelta(hours=4)))
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    feed.matches = (f.record,)
    assert hub._current(other, NOW, {}) is None
    assert hub._current(f, NOW, {})
    assert not hub._current(f, NOW + timedelta(hours=1), {})
    row = engine.Pending.capture(f, p.revision, NOW.timestamp() + 60)
    assert engine.match_pending(feed.matches, {"item": row})["item"].window == f.window
    late = replace(f, kind="window_ended")
    assert "12:00" in render(p, late, NOW + timedelta(hours=8))["message"]


def test_local_time_edges():
    from custom_components.udot_utah.notifications.timing import at_clock, next_departure, wall_time

    p = replace(BASE, timezone="America/Denver", departure="02:30")
    for invalid in ("2027-03-14T02:30", "2101-01-04T12:00"):
        with pytest.raises(ValueError):
            wall_time(p, invalid)
    morning = wall_time(p, "2027-03-14T01:45")
    local = engine._local(p, morning)
    assert at_clock(local, local.date(), "02:30") == wall_time(p, "2027-03-14T03:00")
    # The reminder and drive both fall in the clock gap. At 03:00 the
    # departure has already arrived, so only the following day is eligible.
    assert next_departure(p, morning) == wall_time(p, "2027-03-15T02:30")
    assert next_departure(replace(p, departure="03:05"), morning) == wall_time(p, "2027-03-14T03:05")
    assert next_departure(replace(p, days=(1,)), morning) == wall_time(p, "2027-03-16T02:30")
    assert next_departure(replace(p, start="06:00", end="08:00"), morning) is None
    assert wall_time(p, "2027-11-07T01:30") == datetime(2027, 11, 7, 7, 30, tzinfo=UTC)


async def _control(hub, op, **kwargs):
    return await api._request(
        hub, OWNER, {"op": op, "profile_id": BASE.id, "revision": hub.profiles[BASE.id].revision, **kwargs}
    )


async def test_admin_checked_again_before_controls(delivery, monkeypatch):
    hub, _, admin = delivery
    cmd, schema = hub.hass.data["websocket_api"]["udot_utah/notifications"]
    con = Mock()
    con.user = admin
    msg = schema(
        {"id": 1, "type": "udot_utah/notifications", "op": "mute", "profile_id": BASE.id, "revision": 3}
    )
    cmd(hub.hass, con, msg)
    assert con.send_error.call_args.args[1] == "stale_revision"
    monkeypatch.setattr(hub.hass.auth, "async_get_user", AsyncMock(return_value=None))
    cmd(hub.hass, con, msg)
    assert con.send_error.call_args.args[1] == "unauthorized"


async def test_waiting_controls_require_current_owner_and_revision(delivery):
    hub, _, _ = delivery
    profile = replace(BASE, departure="12:15", recover=True)
    hub.profiles[profile.id] = profile
    other = replace(profile, id="other", owner="other")
    hub.profiles[other.id] = other
    hub.running.add(profile.destination)
    hub.receive(FIRST, NOW)
    await hub.hass.async_block_till_done()

    def listing():
        return api._listing(hub, OWNER)["waiting"]

    def token(reason):
        return next(r["token"] for r in listing()[BASE.id] if r["reason"] == reason)

    assert set(listing()) == {BASE.id}
    assert listing()[BASE.id][0]["recover"]
    initial = token("queued")
    await _control(hub, "friday")
    assert hub.ledger[BASE.id + ":mute"] == NOW.replace(day=9, hour=0).timestamp()
    with pytest.raises(ValueError):
        await _control(hub, "cancel", incident=initial)
    await _control(hub, "unmute")
    hub.holds.clear()
    await _control(hub, "cancel", incident=token("restoring"))
    assert all(k.startswith("other:") for k in hub.pending)
    hub.arrivals[BASE.id] = NOW.timestamp() + 100
    await _control(hub, "cancel", incident=token("arrival"))
    assert not hub.arrivals
    hub._decision(profile, FIRST.identity(profile), NOW.timestamp(), "accepted", "closure_reported")
    action = hub.decisions[-1]["action"]
    with pytest.raises(ValueError):
        await _control(hub, "until_drive", incident=action)
    await _control(hub, "until_drive", incident=action, confirm=True)
    assert hub.reason(profile, FIRST, NOW) == "snoozed"
    await _control(hub, "cancel", incident=token("snoozed"))
    assert hub.reason(profile, FIRST, NOW) == "eligible"
    await _control(hub, "skip")
    assert token("skip") and not api.upcoming_departure(hub.hass, "other", NOW)
    assert not hub._digest(hub.profiles[BASE.id], NOW, departure=True)
    hub.profiles[BASE.id] = replace(hub.profiles[BASE.id], digest="13:00")
    hub.receive(FIRST, NOW)
    assert token("digest")
    await _control(hub, "cancel", incident=token("digest"))
    assert len(hub.holds) == 1 and next(iter(hub.holds)).startswith("other:")


async def test_watch_is_private_one_shot_and_bound_to_current_overlap(delivery, monkeypatch):
    hub, sent, _ = delivery
    hub.profiles[BASE.id] = replace(BASE, triggers=("closure",))
    args = {"when": "2027-01-04T12:30", "duration": 35, "scope": "trip", "confirm": True}
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    feed.snapshot.last_success = NOW - timedelta(hours=1)
    for opts in (
        {"confirm": False},
        {"duration": -2},
        {"scope": "unknown"},
        {"when": "2027-01-07T00:15"},
        {},
    ):
        with pytest.raises(ValueError):
            await _control(hub, "watch", **{**args, **opts})
    assert not hub.watches
    feed.is_available = False
    assert await hub.watch_snapshot("trip", NOW, 1, NOW) is None
    feed.is_available = True
    feed.snapshot.last_success = NOW
    result = await _control(hub, "watch", **args)
    item = result["waiting"][BASE.id][0]
    assert item["reason"] == "watch" and not item["recover"]
    assert "signature" not in str(hub.snapshot())
    await _control(hub, "cancel", incident=item["token"])
    assert not hub.watches
    await _control(hub, "watch", **args)
    await hub.tick(NOW)
    assert not sent
    hub.running.add(BASE.destination)
    feed.matches = (sample("soon", NOW).record,)
    await hub.tick(NOW)
    assert not sent and hub.watches
    hub.running.clear()
    await hub.tick(NOW)
    await hub.hass.async_block_till_done()
    assert not hub.watches and len(sent) == 1 and "I-15" not in str(sent)
    await _control(hub, "watch", **{**args, "when": "2027-01-04T12:30+00:00"})
    await hub._watch(hub.profiles[BASE.id], NOW + timedelta(minutes=30))
    assert not hub.watches
    await _control(hub, "watch", **args)
    await _control(hub, "delete")
    assert not hub.watches

    async def unload(*args):
        hub.entries.clear()
        return "changed"

    monkeypatch.setattr(hub.hass, "async_add_executor_job", unload)
    assert not await hub.watch_snapshot("trip", NOW, 1, NOW)


def test_optional_forecast_reason_requires_evidence():
    fact = sample("forecast", NOW)
    for fields in ({}, {"forecast_info": [{}, {"description": "Rain"}]}):
        changed = replace(fact, record=replace(fact.record, attributes=fields))
        assert render(replace(BASE, fields=("forecast_reason",)), changed, NOW)["message"] == "UDOT"


async def test_review_more_changes_is_owner_only_temporary_and_read_only(delivery):
    hub, sent, _ = delivery
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    records = tuple(replace(FIRST.record, identifier=str(i)) for i in range(5))
    feed.matches = records
    changes = tuple(replace(FIRST, record=r) for r in records)
    f = Fact("trip", "digest", None, "digest", changes=changes)
    await hub._dispatch(BASE, f, "test", NOW)
    assert "+2" in sent[0]["message"]
    summary = api._listing(hub, OWNER)["summaries"][BASE.id]
    assert len(summary["items"]) == 2 and not api._listing(hub, "other")["summaries"]
    assert "summaries" not in hub.snapshot()
    data = _command("notify.mobile_app_phone", sent[0], "abc", False, "controls", summary["token"])[2]["data"]
    assert "#summary=" in data["url"] and len(data["actions"]) == 1 and "intent=" not in str(data)
    assert "I-15" not in str(summary)
    hub.prune(NOW.timestamp() + 1800)
    assert not hub.summaries


async def test_revalidate_watch_and_privileges_after_wait(delivery, monkeypatch):
    hub, sent, user = delivery
    feed = hub.entries["trip"].runtime_data.get_feed("events")
    feed.snapshot.last_success = NOW
    f = Fact("trip", "watch", None, "digest")
    assert await hub._summary(BASE, f, NOW) is None
    await _control(hub, "watch", scope="trip", when="2027-01-04T12:30", duration=30, confirm=True)
    p = hub.profiles[BASE.id]
    assert await hub._summary(p, f, NOW) is None
    assert p.id in hub.watches

    async def revoke(job, *args):
        user.is_admin = False
        return job(*args)

    monkeypatch.setattr(hub.hass, "async_add_executor_job", revoke)
    await hub._dispatch(p, Fact("trip", "digest", None, "digest"), "test", NOW)
    assert hub.decisions[-1]["reason"] == "revoked" and not sent


def test_simulated_holds_follow_real_expiry_and_schedule():
    from custom_components.udot_utah.notifications.preview import _schedule

    p = replace(BASE, quiet_start="22:00", quiet_end="06:00", digest="23:00")
    now = NOW.replace(hour=21)
    assert _schedule(p, now, "digest", False)["until"] == (NOW + timedelta(hours=18)).timestamp()
    assert engine.next_times(p, now) == [
        "2027-01-05 06:00 UTC",
        "2027-01-06 06:00 UTC",
        "2027-01-07 06:00 UTC",
    ]
    assert not engine.next_times(replace(p, digest="", departure="06:00"), now)
    assert _schedule(replace(p, quiet_mode="suppress"), now, "digest", False)["reason"] == "expired"
    assert "Reopening unconfirmed" in engine.digest_text(p, [], 1, False, (sample("removed"),))


async def test_simulated_interval_deadline(delivery):
    hub, _, _ = delivery
    draft = api._listing(hub, OWNER)["profiles"][0]
    draft.update(quiet_start="11:00", quiet_end="12:45")
    for sample_id, outcome in (("soon", "expired"), ("start", "quiet_hold")):
        result = await api._request(hub, OWNER, {"op": "preview", "profile": draft, "scenario": sample_id})
        assert result["reason"] == outcome


@pytest.mark.parametrize("remaining", ["unchanged", "changed", "gone"])
async def test_grouped_closure_waits_for_complete_secondary_feed(delivery, remaining):
    hub, sent, _ = delivery
    p = replace(BASE, scopes=("trip", "second"), triggers=("closure",))
    hub.profiles[p.id] = p
    hub.running.add(p.destination)
    hub.receive(FIRST, NOW)
    hub.running.clear()
    a = hub.entries["trip"].runtime_data.get_feed("events")
    a.matches = ()
    a.baseline = {}
    b = SimpleNamespace(
        is_available=False, matches=(), baseline={FIRST.record.identifier: FIRST.record}, snapshot=a.snapshot
    )
    runtime = SimpleNamespace(last_update_success=True, uses_metric=False, get_feed={"events": b}.get)
    hub.entries["second"] = SimpleNamespace(entry_id="second", runtime_data=runtime, options={})
    left = replace(FIRST, kind="left_scope")
    hub.receive(left, NOW)
    hub._release(p, NOW)
    assert not sent and hub.holds
    assert api._listing(hub, OWNER)["waiting"][BASE.id][0]["scopes"] == ["second"]
    assert hub._verified(p, left, NOW, None) is None
    b.is_available = True
    if remaining != "gone":
        b.matches = (FIRST.record if remaining == "unchanged" else replace(FIRST.record, title="Changed"),)
    else:
        b.baseline = {}
        hub.receive(replace(left, scope="second"), NOW)
    hub._release(p, NOW)
    await hub.hass.async_block_till_done()
    assert len(sent) == int(remaining == "unchanged")
    assert not hub.holds


async def test_skipped_tick_across_midnight_keeps_tonight_free(delivery):
    hub, _, _ = delivery
    p = replace(BASE, departure="00:14")
    hub.profiles[p.id] = p
    hub.running.add(p.destination)
    midnight = NOW.replace(hour=0)
    await hub.tick(midnight - timedelta(minutes=2))
    await hub.tick(midnight)
    assert hub.ledger[p.id + ":leaving"] == (midnight + timedelta(minutes=14)).timestamp()
    assert p.id + ":departure:2027-01-03" in hub.ledger
    await hub.tick(midnight + timedelta(hours=23, minutes=59))
    assert hub.ledger[p.id + ":leaving"] == (midnight + timedelta(days=1, minutes=14)).timestamp()
    with pytest.raises(ValueError):
        await _control(hub, "watch", scope="trip", when="0001-01-01T00:01+07:00", duration=30, confirm=True)


async def test_real_storage_failure_does_not_authorize_delivery(delivery, monkeypatch):
    """Core handles WriteError inside its storage helper. Verify memory and disk independently."""
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.util.file import WriteError

    hub, sent, _ = delivery
    p = replace(BASE, recover=True)
    hub.profiles[p.id] = p
    await hub.store.async_save(hub.snapshot())
    with monkeypatch.context() as scope:
        scope.setattr(type(hub.store._io), "async_write", AsyncMock(side_effect=WriteError("No space")))
        with pytest.raises(HomeAssistantError):
            await _control(hub, "delete")
        assert hub.profiles[p.id] == p
        fresh = Delivery(hub.hass)
        await fresh.load()
        assert fresh.profiles[p.id] == p
        await hub._dispatch(p, FIRST, "test", NOW)
        assert not sent and hub.decisions[-1]["reason"] == "storage_failed"
    with monkeypatch.context() as scope:
        scope.setattr(hub.hass, "state", engine.CoreState.stopping)
        with pytest.raises(HomeAssistantError):
            await _control(hub, "mute")
    await hub.store._async_write_data({"data": hub.snapshot(), "key": hub.store.key, "version": 1})


async def test_shared_destination_rotates_held_profiles(delivery, monkeypatch):
    """Two profiles competing for a single burst slot must each get a turn."""
    hub, sent, _ = delivery
    first = replace(BASE, burst=1, alias="First")
    other = replace(first, id="second", alias="Second")
    hub.profiles = {first.id: first, other.id: other}
    hub.last_offer[first.id] = NOW.timestamp() - 900
    hub.running.add(first.destination)
    hub.receive(FIRST, NOW)
    hub.running.clear()
    await hub.tick(NOW)
    await hub.hass.async_block_till_done()
    assert len(sent) == 1 and "Second" in sent[0]["title"]
    later = NOW + timedelta(minutes=10)
    monkeypatch.setattr(engine.dt_util, "utcnow", lambda: later)
    await hub.tick(later)
    await hub.hass.async_block_till_done()
    assert len(sent) == 2 and "First" in sent[1]["title"]
