# Copyright 2026 - Foobucket
"""Administrator-only UDOT notification profiles and coordinator callbacks."""

from __future__ import annotations

import logging
import secrets
from dataclasses import asdict, replace
from datetime import datetime
from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_utc_time_change
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from ..records import TrafficRecord
from .engine import ACTION_LIFETIME, MAX_PROFILES, Delivery, _local, next_times
from .policy import Fact, Profile
from .render import render, sample

if TYPE_CHECKING:
    from .. import UdotConfigEntry

_DELIVERY = HassKey[Delivery]("udot_utah.delivery")
type Object = dict[str, Any]


async def async_setup_notifications(hass: HomeAssistant) -> None:
    """Load local rules once. Network services stay idle until a recipient opts in."""
    delivery = Delivery(hass)
    try:
        await delivery.load()
    except KeyError, TypeError, ValueError, OSError, HomeAssistantError, AttributeError, NotImplementedError:
        # An invalid rule must not stop traffic updates or be silently overwritten.
        logging.getLogger(__name__).error(
            "Cannot read notification settings. Delivery is disabled. Restore the notification store and restart Home Assistant."
        )
        return
    hass.data[_DELIVERY] = delivery
    websocket_api.async_register_command(hass, _command)


@callback
def upcoming_departure(hass: HomeAssistant, entry_id: str, now: datetime) -> bool:
    """Prioritize existing requests during a trip's configured departure window."""
    delivery = hass.data.get(_DELIVERY)
    if not delivery:
        return False
    for profile in delivery.profiles.values():
        if not profile.enabled or not profile.departure or entry_id not in profile.scopes:
            continue
        local = _local(profile, now)
        hours, minutes = map(int, profile.departure.split(":"))
        delta = (hours - local.hour) * 60 + minutes - local.minute
        reminder = Fact(entry_id, "departure", None, "digest")
        if delta % 1440 <= profile.departure_lead and delivery.reason(profile, reminder, now) == "eligible":
            return True
    return False


@callback
def async_watch_scope(hass: HomeAssistant, entry: UdotConfigEntry) -> None:
    """Attach the local clock for the lifetime of the first through last scope."""
    if (delivery := hass.data.get(_DELIVERY)) is None:
        return
    if not delivery.entries:
        delivery.stop_clock = async_track_utc_time_change(hass, delivery.tick, second=0)
    delivery.entries[entry.entry_id] = entry

    @callback
    def remove() -> None:
        delivery.entries.pop(entry.entry_id, None)
        delivery.holds = {k: v for k, v in delivery.holds.items() if v[0].scope != entry.entry_id}
        if not delivery.entries:
            delivery.stop_clock()

    entry.async_on_unload(remove)


async def async_forget_scope(hass: HomeAssistant, entry_id: str) -> None:
    """Revoke subscriptions on permanent deletion. Do not silently reroute a profile."""
    if delivery := hass.data.get(_DELIVERY):
        async with delivery.lock:
            for p in tuple(delivery.profiles.values()):
                if entry_id in p.scopes:
                    delivery.purge(p.id)
            await delivery.store.async_save(delivery.snapshot())


@callback
def async_notify(
    hass: HomeAssistant,
    entry_id: str,
    source: str,
    record: TrafficRecord | None,
    kind: str,
    phase: str = "unknown",
    after_gap: bool = False,
) -> None:
    """Forward one material fact. A task performs I/O outside the update listener."""
    if (delivery := hass.data.get(_DELIVERY)) and delivery.profiles:
        delivery.receive(Fact(entry_id, source, record, kind, phase, after_gap), dt_util.utcnow())


def _listing(engine: Delivery, owner: str) -> Object:
    """Never send another recipient's rules, hidden targets or history to a browser."""
    owned = {pid: p for pid, p in engine.profiles.items() if p.owner == owner}
    expires = dt_util.utcnow().timestamp() - ACTION_LIFETIME
    return {
        "profiles": [
            {k: v for k, v in asdict(p).items() if k != "owner"}
            | {"muted_until": engine.ledger.get(p.id + ":mute", 0)}
            for p in owned.values()
        ],
        "destinations": engine.destinations(),
        "decisions": [
            {
                "profile_id": r["profile_id"],
                "at": r["at"],
                "reason": r["reason"],
                "kind": r["kind"],
                "incident": r["action"] if r["at"] > expires and r["kind"] != "digest" else "",
            }
            for r in reversed(engine.decisions)
            if r["profile_id"] in owned
        ],
    }


async def _profile(engine: Delivery, owner: str, draft: Object, *, saving: bool = False) -> Profile:
    """Validate in a worker because ZoneInfo may need to open its database."""
    values = dict(draft)
    pid = values.pop("id", None)
    old = engine.profiles.get(pid)
    revision = values.pop("revision", 0)
    if pid and (old is None or old.owner != owner or revision != old.revision):
        raise ValueError("Stale profile")
    values.pop("muted_until", None)
    p = await engine.hass.async_add_executor_job(
        lambda: Profile(**values, owner=owner, id=pid or secrets.token_hex(12), revision=revision + 1)
    )
    # Revocation must work when a phone is removed or a trip fails to load.
    # A stale reference can only be retained in a disabled copy of its own rule.
    if saving and not p.enabled and old and p.scopes == old.scopes and p.destination == old.destination:
        return p
    if not set(p.scopes) <= engine.entries.keys() or p.destination not in engine.destinations():
        raise ValueError("Invalid subscription")
    return p


async def _request(engine: Delivery, owner: str, msg: Object) -> Object:
    """Serialized writes require the exact previous revision of the edited rule."""
    op = msg["op"]
    now = dt_util.utcnow()
    stamp = now.timestamp()
    if op == "list":
        return _listing(engine, owner)
    if op in {"preview", "test", "save"}:
        p = await _profile(engine, owner, msg["profile"], saving=op == "save")
        if op != "save":
            example = replace(sample(msg.get("scenario", "first")), scope=p.scopes[0])
            reason = engine.evaluate(p, example, now) if p.matches(example) else "filtered"
            preview = replace(p, alias="") if op == "test" else p
            payload = render(preview, example, _local(p, now))
            if op == "test":
                test_key = owner + ":test"
                if msg.get("confirm") is not True or engine.ledger.get(test_key, 0) > stamp:
                    raise ValueError("Confirm or wait a minute")
                engine.ledger[test_key] = stamp + 60
                # Speakers may discard the title and read only the message.
                marker = "Prueba · " if p.language == "es" else "Test · "
                payload = {field: marker + value for field, value in payload.items()}
                reason = await engine.send(p, payload, "test")
            overlap = [
                existing.name
                for existing in engine.profiles.values()
                if existing.owner == owner
                and existing.id != p.id
                and existing.enabled
                and set(existing.scopes).intersection(p.scopes)
                and set(existing.triggers).intersection(p.triggers)
            ]
            return {
                **payload,
                "reason": reason,
                "overlap": overlap,
                "next_times": await engine.hass.async_add_executor_job(next_times, p, now),
            }
        if len(engine.profiles) >= MAX_PROFILES and p.id not in engine.profiles:
            raise ValueError("Profile limit")
        # A failed write must never enable a draft for the current session.
        saved = [asdict(old) for old in engine.profiles.values() if old.id != p.id]
        snapshot = engine.snapshot()
        snapshot["profiles"] = [*saved, asdict(p)]
        snapshot["pending"] = {
            key: row for key, row in snapshot["pending"].items() if not key.startswith(p.id + ":")
        }
        snapshot["decisions"] = [
            {**row, "action": ""} if row["profile_id"] == p.id else row for row in snapshot["decisions"]
        ]
        for suffix in (":waiting", ":leaving", ":overflow"):
            snapshot["ledger"].pop(p.id + suffix, None)
        await engine.store.async_save(snapshot)
        engine.clear_queue(p.id)
        engine.profiles[p.id] = p
        # Another dashboard may have saved a different new profile during editing.
        return _listing(engine, owner) | {"saved_id": p.id}
    else:
        p = engine.profiles[msg["profile_id"]]
        if p.owner != owner:
            raise ValueError("Unknown profile")
        if op == "delete":
            engine.purge(p.id)
        elif op in {"mute", "unmute"}:
            engine.ledger[p.id + ":mute"] = stamp + (86400 if op == "mute" else 0)
        elif op in {"ack", "snooze"}:
            key = next(
                (
                    d["incident"]
                    for d in engine.decisions
                    if d["profile_id"] == p.id
                    and d["kind"] != "digest"
                    and d["action"]
                    and d["action"] == msg["incident"]
                    and d["at"] > stamp - ACTION_LIFETIME
                ),
                None,
            )
            if not key:
                raise ValueError("Expired action")
            for d in engine.decisions:
                if d["profile_id"] == p.id and d["incident"] == key:
                    d["action"] = ""
            engine.ledger[f"{p.id}:snooze:{key}"] = stamp + (1800 if op == "snooze" else 86400)
            engine.holds.pop(f"{p.id}:{key}", None)
            engine.pending.pop(f"{p.id}:{key}", None)
        else:
            raise ValueError("Unknown operation")
    await engine.store.async_save(engine.snapshot())
    return _listing(engine, owner)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "udot_utah/notifications",
        probatio.Required("op"): str,
        probatio.Optional("profile"): dict,
        probatio.Optional("profile_id"): str,
        probatio.Optional("incident"): str,
        probatio.Optional("scenario"): str,
        probatio.Optional("confirm"): bool,
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def _command(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: Object) -> None:
    """Use the signed-in administrator's identity for every mutation and test."""
    engine = hass.data[_DELIVERY]
    try:
        async with engine.lock:
            result = await _request(engine, connection.user.id, msg)
    except KeyError, TypeError, ValueError, OSError, HomeAssistantError:
        connection.send_error(msg["id"], "invalid_settings", "Check this profile, destination and revision.")
    else:
        connection.send_result(msg["id"], result)
