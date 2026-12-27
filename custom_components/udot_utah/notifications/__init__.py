# Copyright 2026 - Foobucket
"""Administrator-only UDOT notification profiles and coordinator callbacks."""

from __future__ import annotations

import logging
import secrets
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_utc_time_change
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from ..records import TrafficRecord
from .controls import StaleRevision, apply_control, waiting
from .engine import ACTION_LIFETIME, MAX_PROFILES, Delivery
from .policy import Fact, Profile
from .preview import preview
from .timing import local_time as _local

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
        early = delta % 1440 == profile.departure_lead + 1
        check = now + timedelta(minutes=1) if early else now
        if (
            delta % 1440 <= profile.departure_lead + 1
            and delivery.ledger.get(profile.id + ":skip", 0) <= now.timestamp()
            and delivery.reason(profile, reminder, check) == "eligible"
        ):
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
    window: tuple[datetime, datetime] | None = None,
) -> None:
    """Forward one material fact. A task performs I/O outside the update listener."""
    if (delivery := hass.data.get(_DELIVERY)) and delivery.profiles:
        delivery.receive(
            Fact(entry_id, source, record, kind, phase, after_gap, window=window), dt_util.utcnow()
        )


def _listing(engine: Delivery, owner: str) -> Object:
    """Never send another recipient's rules, hidden targets or history to a browser."""
    owned = {pid: p for pid, p in engine.profiles.items() if p.owner == owner}
    now = dt_util.utcnow()
    expires = now.timestamp() - ACTION_LIFETIME
    return {
        "profiles": [
            {k: v for k, v in asdict(p).items() if k != "owner"}
            | {"muted_until": engine.ledger.get(p.id + ":mute", 0)}
            for p in owned.values()
        ],
        "destinations": engine.destinations(),
        "waiting": {p.id: list(waiting(engine, p, now).values()) for p in owned.values()},
        "summaries": {
            pid: row
            for pid, row in engine.summaries.items()
            if pid in owned and row["expires"] > now.timestamp()
        },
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
    if type(revision) is not int or (pid and (old is None or old.owner != owner or revision != old.revision)):
        raise StaleRevision("Stale profile")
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
            payload = await preview(engine, p, msg, now)
            if op == "test":
                test_key = owner + ":test"
                if msg.get("confirm") is not True or engine.ledger.get(test_key, 0) > stamp:
                    raise ValueError("Confirm or wait a minute")
                engine.ledger[test_key] = stamp + 60
                # Speakers may discard the title and read only the message.
                marker = "Prueba · " if p.language == "es" else "Test · "
                payload = {field: marker + value for field, value in payload.items()}
                payload["reason"] = await engine.send(p, payload, "test")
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
                "overlap": overlap,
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
        for suffix in (":waiting", ":leaving", ":overflow", ":skip"):
            snapshot["ledger"].pop(p.id + suffix, None)
        await engine.store.async_save(snapshot)
        engine.clear_queue(p.id)
        engine.profiles[p.id] = p
        # Another dashboard may have saved a different new profile during editing.
        return _listing(engine, owner) | {"saved_id": p.id}
    await apply_control(engine, owner, msg, now)
    return _listing(engine, owner)


@websocket_api.websocket_command(
    {
        probatio.Required("type"): "udot_utah/notifications",
        probatio.Required("op"): str,
        probatio.Optional("profile"): dict,
        probatio.Optional("profile_id"): str,
        probatio.Optional("incident"): str,
        probatio.Optional("scenario"): str,
        probatio.Optional("revision"): int,
        probatio.Optional("when"): str,
        probatio.Optional("scope"): str,
        probatio.Optional("duration"): int,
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
            user = await hass.auth.async_get_user(connection.user.id)
            if not user or not user.is_active or not user.is_admin or user.id != connection.user.id:
                connection.send_error(msg["id"], "unauthorized", "Administrator access required.")
                return
            result = await _request(engine, connection.user.id, msg)
    except StaleRevision:
        connection.send_error(msg["id"], "stale_revision", "Reload this profile.")
    except KeyError, TypeError, ValueError, OSError, HomeAssistantError:
        connection.send_error(msg["id"], "invalid_settings", "Check this profile, destination and revision.")
    else:
        connection.send_result(msg["id"], result)
