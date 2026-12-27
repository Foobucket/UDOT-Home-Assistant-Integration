# Copyright 2026 - Foobucket
"""Owner-scoped, revision-checked controls for waiting messages and exceptions."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Any

from homeassistant.util import dt as dt_util

from .engine import ACTION_LIFETIME, Delivery, Watch
from .policy import Profile
from .timing import at_clock, local_time, next_departure, wall_time

type Object = dict[str, Any]


class StaleRevision(ValueError):
    """Another editor changed this profile or a pending notice expired."""


def waiting(engine: Delivery, p: Profile, now: datetime) -> dict[str, Object]:
    """Use short-lived opaque IDs. Do not expose ledger keys or other recipients."""
    rows: dict[str, Object] = {}
    stamp = now.timestamp()

    def add(
        key: str, reason: str, expires: float, scope: str = "", recover: bool = False, kind: str = ""
    ) -> None:
        if expires <= stamp:
            return
        token = sha256(repr((key, expires, p.revision, reason, scope, kind)).encode()).hexdigest()[:32]
        rows[key] = {
            "token": token,
            "reason": reason,
            "expires": expires,
            "scopes": [scope] if scope else p.scopes,
            "next_check": (int(stamp / 60) + 1) * 60,
            "recover": recover,
            "kind": kind,
        }

    prefix = p.id + ":"
    for key, (f, end) in engine.holds.items():
        if key.startswith(prefix):
            reason = engine.reason(p, f, now)
            if reason == "eligible":
                reason = (
                    "digest" if p.digest and not (f.priority and p.escalation == "immediate") else "queued"
                )
            add(key, reason, end, f.scope, key in engine.pending, f.kind)
            if key in rows and p.group and f.record and len(p.scopes) > 1:
                matches = [
                    scope
                    for scope in p.scopes
                    if (entry := engine.entries.get(scope))
                    and (feed := entry.runtime_data.get_feed(f.source))
                    and f.record.identifier in (getattr(feed, "baseline", None) or {})
                ]
                rows[key]["scopes"] = matches or [f.scope]
    for key, row in engine.pending.items():
        if key.startswith(prefix) and key not in engine.holds:
            add(key, "restoring", row.expires, row.scope, True, row.kind)
    for suffix in ("mute", "waiting", "leaving", "skip"):
        key = prefix + suffix
        add(key, suffix, engine.ledger.get(key, 0), recover=True)
    for key, end in engine.ledger.items():
        if key.startswith(prefix + "snooze:"):
            add(key, "snoozed", end, recover=True)
    add(prefix + "arrival", "arrival", engine.arrivals.get(p.id, 0))
    if watch := engine.watches.get(p.id):
        add(prefix + "watch", "watch", watch.departure.timestamp(), watch.scope)
    return rows


async def apply_control(engine: Delivery, owner: str, msg: Object, now: datetime) -> None:
    """Stage a narrow transaction on the storage snapshot. Failed writes change nothing."""
    op = msg["op"]
    p = engine.profiles[msg["profile_id"]]
    if p.owner != owner:
        raise ValueError("Unknown profile")
    if type(msg.get("revision")) is not int or p.revision != msg.get("revision"):
        raise StaleRevision
    prefix = p.id + ":"
    stamp = now.timestamp()
    drive = next_departure(p, now, engine.ledger.get(prefix + "skip", 0))
    write: dict[str, float] = {}
    remove = ""
    incident = ""
    watch: Watch | None = None
    if op == "watch":
        scope = msg.get("scope")
        duration = msg.get("duration")
        if not (
            msg.get("confirm") is True
            and p.enabled
            and scope in p.scopes
            and type(duration) is int
            and 1 <= duration <= 720
        ):
            raise ValueError("Invalid watch")
        value = msg["when"]
        departure = datetime.fromisoformat(value)
        if not 1971 <= departure.year <= 2100:
            raise ValueError("Invalid date")
        departure = departure.astimezone(UTC) if departure.tzinfo else wall_time(p, value)
        if not now < departure <= now + timedelta(days=1):
            raise ValueError("Invalid departure")
        watch = await engine.watch_snapshot(scope, departure, duration, now)
        if not watch or dt_util.utcnow() >= departure or engine.profiles.get(p.id) != p:
            raise StaleRevision
    elif op == "cancel":
        remove = next(
            (key for key, row in waiting(engine, p, now).items() if row["token"] == msg["incident"]), ""
        )
        if not remove:
            raise StaleRevision
    elif op in {"mute", "unmute", "friday"}:
        local = local_time(p, now)
        saturday = local.date() + timedelta(days=(4 - local.weekday()) % 7 + 1)
        end = at_clock(local, saturday, "00:00").timestamp()
        write[prefix + "mute"] = {"mute": stamp + 86400, "unmute": 0, "friday": end}[op]
    elif op == "skip" and drive:
        write[prefix + "skip"] = drive.timestamp()
        remove = prefix + "leaving"
    elif op in {"ack", "snooze", "until_drive"}:
        incident = next(
            (
                d["incident"]
                for d in engine.decisions
                if d["profile_id"] == p.id
                and d["kind"] != "digest"
                and d["action"]
                and d["action"] == msg["incident"]
                and d["at"] > stamp - ACTION_LIFETIME
            ),
            "",
        )
        if not incident or (op == "until_drive" and (not drive or msg.get("confirm") is not True)):
            raise ValueError("Expired action")
        write[prefix + "snooze:" + incident] = (
            drive.timestamp()
            if op == "until_drive" and drive
            else stamp + (1800 if op == "snooze" else 86400)
        )
        remove = prefix + incident
    elif op != "delete":
        raise ValueError("Unknown operation")

    snapshot = engine.snapshot()
    deletion = op == "delete"
    revised = replace(p, revision=p.revision + 1)
    if deletion:
        snapshot["profiles"] = [row for row in snapshot["profiles"] if row["id"] != p.id]
        snapshot["decisions"] = [row for row in snapshot["decisions"] if row["profile_id"] != p.id]
        snapshot["reservations"].pop(p.id, None)
        for section in ("ledger", "readings", "pending"):
            snapshot[section] = {key: v for key, v in snapshot[section].items() if not key.startswith(prefix)}
    else:
        for row in snapshot["profiles"]:
            if row["id"] == p.id:
                row["revision"] = revised.revision
        snapshot["ledger"].update(write)
        snapshot["ledger"].pop(remove, None)
        snapshot["pending"].pop(remove, None)
        for key, row in snapshot["pending"].items():
            if key.startswith(prefix):
                row["revision"] = revised.revision
        if incident:
            snapshot["decisions"] = [
                {**d, "action": ""} if d["profile_id"] == p.id and d["incident"] == incident else d
                for d in snapshot["decisions"]
            ]
    await engine.store.async_save(snapshot)
    if deletion:
        engine.purge(p.id)
        return
    engine.profiles[p.id] = revised
    engine.ledger.update(write)
    engine.ledger.pop(remove, None)
    engine.pending.pop(remove, None)
    engine.holds.pop(remove, None)
    if watch:
        engine.watches[p.id] = watch
    if remove == prefix + "watch":
        engine.watches.pop(p.id, None)
    if remove == prefix + "arrival":
        engine.arrivals.pop(p.id, None)
    for key, pending in engine.pending.items():
        if key.startswith(prefix):
            engine.pending[key] = replace(pending, revision=revised.revision)
    if incident:
        for d in engine.decisions:
            if d["profile_id"] == p.id and d["incident"] == incident:
                d["action"] = ""
