# Copyright 2026 - Foobucket
"""Per-installation notification scheduling, deduplication and dispatch."""

from __future__ import annotations

import asyncio
import secrets
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from ..definitions import DOMAIN
from ..records import TrafficRecord
from ..reports import get_report_phase, get_report_windows
from .policy import PERSISTENT, Fact, Profile, schedule_zone
from .render import render

if TYPE_CHECKING:
    from .. import UdotConfigEntry

type Object = dict[str, Any]
type Indexes = dict[tuple[str, str], dict[str, TrafficRecord]]
MAX_PROFILES = 32
MAX_HISTORY = 200
MAX_HOLDS = 256
RETENTION = 48 * 3600
ACTION_LIFETIME = 30 * 60


def _local(p: Profile, now: datetime) -> datetime:
    """Timezone objects are preloaded when the rule is validated in the executor."""
    return now.astimezone(schedule_zone(p.timezone)) if p.timezone else dt_util.as_local(now)


def _lookup(
    records: tuple[TrafficRecord, ...], key: tuple[str, str], identifier: str, indexes: Indexes | None
) -> TrafficRecord | None:
    """Index once per delayed batch. An isolated dispatch only needs one match."""
    if indexes is None:
        return next((r for r in records if r.identifier == identifier), None)
    if key not in indexes:
        indexes[key] = {r.identifier: r for r in records}
    return indexes[key].get(identifier)


def _upcoming(entry_id: str, records: tuple[TrafficRecord, ...], lead: int, now: datetime) -> list[Fact]:
    """Find reminders within the current minute without calling the provider."""
    result = []
    for record in records:
        for window in get_report_windows(record):
            if 0 <= (now - window.start).total_seconds() + lead * 60 < 60:
                result.append(Fact(entry_id, record.source, record, "starting_soon", "scheduled"))
                break
    return result


def next_times(p: Profile, now: datetime) -> list[str]:
    """Find the next three eligible days. Iterate in UTC across repeated or skipped hours."""
    times: list[str] = []
    day = None
    moment = now.replace(second=0, microsecond=0)
    delta = timedelta(minutes=1)
    # This bounded preview runs in a worker. It reads no Home Assistant state.
    for _ in range(23 * 1440):
        moment += delta
        local = _local(p, moment)
        if local.date() == day or (p.digest and local.strftime("%H:%M") != p.digest):
            continue
        if p.permitted(local) == "eligible":
            day = local.date()
            times.append(local.strftime("%Y-%m-%d %H:%M %Z"))
            if len(times) == 3:
                break
    return times


def _command(destination: str, payload: dict[str, str], thread: str, es: bool) -> tuple[str, str, Object]:
    """Only allow fixed integrations or a deliberately named local adapter script."""
    domain, service = destination.split(".", 1)
    data: Object = dict(payload)
    if destination == PERSISTENT:
        data["notification_id"] = f"udot_{thread}"
    elif domain == "notify" and service.startswith("mobile_app_"):
        # A phone button does not establish identity. All mutations happen after
        # authorization on the panel. Never embed mobile tokens or trip IDs here.
        uri = "/udot-utah?notifications=1"
        data["data"] = {
            "tag": f"udot_{thread}",
            "url": uri,
            "clickAction": uri,
            "actions": [
                {
                    "action": "URI",
                    "uri": uri,
                    "title": "Revisar" if es else "Review",
                    "authenticationRequired": True,
                }
            ],
        }
    elif domain == "notify":
        service = "send_message"
        data["entity_id"] = destination
    return domain, service, data


class _NotificationStore(Store[Object]):
    """Require an explicit migration before replacing an unfamiliar rule format."""

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: Object
    ) -> Object:
        """Even a minor downgrade could discard a newer privacy preference."""
        raise ValueError("Unsupported notification storage version")


class Delivery:
    """A local store holds control metadata but never complete incident bodies."""

    stop_clock: Callable[[], None]

    def __init__(self, hass: HomeAssistant) -> None:
        """Keep separate state for each Home Assistant instance."""
        self.hass = hass
        self.store = _NotificationStore(hass, 1, f"{DOMAIN}.notifications", private=True, atomic_writes=True)
        self.profiles: dict[str, Profile] = {}
        self.entries: dict[str, UdotConfigEntry] = {}
        self.decisions: deque[Object] = deque(maxlen=MAX_HISTORY)
        self.ledger: dict[str, float] = {}
        self.holds: dict[str, tuple[Fact, float]] = {}
        self.running: set[str] = set()
        self.reservations: dict[str, list[float]] = {}
        self.readings: dict[str, tuple[str, float]] = {}
        self.last_tick: datetime | None = None
        self.lock = asyncio.Lock()

    async def load(self) -> None:
        """Reject invalid profiles rather than relaxing a privacy preference."""
        data = await self.store.async_load() or {}
        for row in data.get("profiles", []):
            profile = await self.hass.async_add_executor_job(lambda values: Profile(**values), row)
            self.profiles[profile.id] = profile
        self.ledger = data.get("ledger", {})
        self.reservations = data.get("reservations", {})
        self.readings = data.get("readings", {})
        self.decisions.extend(data.get("decisions", []))
        self.prune(dt_util.utcnow().timestamp())

    def snapshot(self) -> Object:
        """Serialize only explicit configuration and bounded, pseudonymous history."""
        return {
            "profiles": [asdict(p) for p in self.profiles.values()],
            "ledger": dict(self.ledger),
            "readings": dict(self.readings),
            "reservations": {pid: list(stamps) for pid, stamps in self.reservations.items()},
            "decisions": list(self.decisions),
        }

    def prune(self, stamp: float) -> None:
        """Bound memory even when an unusually large statewide feed changes."""
        while self.decisions and self.decisions[0]["at"] < stamp - RETENTION:
            self.decisions.popleft()
        self.ledger = {k: t for k, t in self.ledger.items() if t > stamp}
        self.readings = {k: v for k, v in self.readings.items() if v[1] > stamp}
        self.reservations = {
            pid: [s for s in times if s > stamp - 600]
            for pid, times in self.reservations.items()
            if pid in self.profiles
        }
        self.holds = {k: v for k, v in self.holds.items() if v[1] > stamp}

    def purge(self, pid: str) -> None:
        """Clear pending work when a profile is revoked or replaced."""
        self.profiles.pop(pid, None)
        self.reservations.pop(pid, None)
        self.readings = {k: v for k, v in self.readings.items() if not k.startswith(pid + ":")}
        self.ledger = {k: t for k, t in self.ledger.items() if not k.startswith(pid + ":")}
        self.holds = {k: v for k, v in self.holds.items() if not k.startswith(pid + ":")}
        self.decisions = deque((d for d in self.decisions if d["profile_id"] != pid), maxlen=MAX_HISTORY)

    def destinations(self) -> list[str]:
        """Include only installed and explicitly supported notification destinations."""
        options = {PERSISTENT}
        for domain, prefix in (("notify", "mobile_app_"), ("script", "udot_")):
            options.update(
                f"{domain}.{s}"
                for s in self.hass.services.async_services_for_domain(domain)
                if s.startswith(prefix)
            )
        options.update(self.hass.states.async_entity_ids("notify"))
        return sorted(options)

    def _decision(self, p: Profile, key: str, stamp: float, reason: str, kind: str = "") -> None:
        """Do not retain report labels, template content or recipients in diagnostics."""
        self.decisions.append(
            {
                "profile_id": p.id,
                "incident": key,
                "at": stamp,
                "reason": reason,
                "kind": kind,
                "action": secrets.token_hex(16),
            }
        )
        self.store.async_delay_save(self.snapshot, 5)

    def reason(self, p: Profile, f: Fact, now: datetime) -> str:
        """The same decision path drives previews, initial and deferred deliveries."""
        if not p.enabled:
            return "disabled"
        stamp = now.timestamp()
        if self.ledger.get(p.id + ":mute", 0) > stamp:
            return "muted"
        if self.ledger.get(f"{p.id}:snooze:{f.identity(p)}", 0) > stamp:
            return "snoozed"
        if p.helper and not self.hass.states.is_state(p.helper, "on"):
            return "helper_off"
        return p.permitted(_local(p, now))

    @callback
    def receive(self, fact: Fact, now: datetime) -> None:
        """Handle material changes before the blueprint's entity or briefing limits."""
        for p in self.profiles.values():
            if not p.enabled or fact.scope not in p.scopes:
                continue
            key = f"{p.id}:{fact.identity(p)}"
            if key in self.readings and self.readings[key][0] != fact.measurement():
                self.readings.pop(key)
            if fact.kind in {"removed", "left_scope", "closure_withdrawn", "window_ended"}:
                self.holds.pop(key, None)
                self.ledger.pop(key, None)
                # A recurrence within 30 seconds is still a new closure.
                for kind in ("closure_reported", "closure_escalated", "window_started", "added"):
                    self.ledger.pop(f"{key}:kind:{kind}", None)
            if p.matches(fact):
                self.offer(p, fact, now)

    def evaluate(self, p: Profile, f: Fact, now: datetime, *, deferred: bool = False) -> str:
        """Shared side-effect-free policy for dispatch, delayed checks and preview."""
        # The coordinator also publishes changes to this module.
        from ..summaries import is_recent

        stamp = now.timestamp()
        incident = f.identity(p)
        key = f"{p.id}:{incident}"
        reason = self.reason(p, f, now)
        last = f"{key}:kind:{f.kind}"
        entry = self.entries.get(f.scope)
        if entry is None:
            return "unloaded"
        if reason != "eligible":
            return reason
        if (
            f.category in {"weather", "plow"}
            and f.record
            and f.kind != "stale"
            and not is_recent(f.record, now, entry.options)
        ):
            return "old_observation"
        # A concurrent overlapping scope sees the same report. Preserve an
        # escalation, and never let an unrelated road's cooldown suppress it.
        if not deferred and self.ledger.get(last, 0) > stamp:
            return "duplicate"
        if (signature := f.measurement()) and self.readings.get(key, ("", 0))[0] == signature:
            return "unchanged"
        if (
            self.ledger.get(key, 0) > stamp
            and not f.priority
            and f.kind not in {"removed", "left_scope", "closure_withdrawn"}
        ):
            return "cooldown"
        if p.digest and f.kind != "digest":
            return "digest"
        if p.destination in self.running or self._burst(p, stamp):
            return "queued"
        return "eligible"

    def offer(self, p: Profile, f: Fact, now: datetime, *, deferred: bool = False) -> None:
        """Reserve the destination before starting a service call outside the coordinator."""
        stamp = now.timestamp()
        incident = f.identity(p)
        key = f"{p.id}:{incident}"
        reason = self.evaluate(p, f, now, deferred=deferred)
        if reason in {"queued", "quiet_hold", "digest"}:
            if len(self.holds) < MAX_HOLDS or key in self.holds:
                self.holds[key] = (f, stamp + 86400)
            else:
                self.ledger[p.id + ":overflow"] = stamp + 86400
                reason = "overflow"
        if reason == "eligible":
            if len(self.ledger) > 4090:
                self.prune(stamp)
                if len(self.ledger) > 4090:
                    self._decision(p, incident, stamp, "capacity")
                    return
            self.holds.pop(key, None)
            self.ledger[key] = stamp + p.cooldown * 60
            self.ledger[f"{key}:kind:{f.kind}"] = stamp + 30
            if signature := f.measurement():
                self.readings[key] = signature, stamp + RETENTION
            self.reservations.setdefault(p.id, []).append(stamp)
            self.running.add(p.destination)
            # Log the reservation first. Home Assistant may run an eager
            # service task to completion before async_create_task returns.
            self._decision(p, incident, stamp, reason, f.kind)
            self.hass.async_create_task(self._dispatch(p, f, incident, now), "UDOT notification")
            return
        self._decision(p, incident, stamp, reason, f.kind)

    def _burst(self, p: Profile, stamp: float) -> bool:
        """Count recent dispatches across profiles sharing the same target."""
        return (
            sum(
                value > stamp - 600
                for pid, times in self.reservations.items()
                if self.profiles[pid].destination == p.destination
                for value in times
            )
            >= p.burst
        )

    async def _dispatch(self, p: Profile, f: Fact, incident: str, now: datetime) -> None:
        """Use the currently authorized identity, handling slow targets independently."""
        try:
            user = await self.hass.auth.async_get_user(p.owner)
            entry = self.entries.get(f.scope)
            if self.profiles.get(p.id) != p or entry is None:
                return
            reason = "revoked"
            if (
                user
                and user.is_active
                and user.is_admin
                and self.reason(p, f, dt_util.utcnow()) == "eligible"
            ):
                # Both a large change batch and authorization can yield. A newer
                # refresh may have withdrawn this report while we were waiting.
                current = f if f.kind == "digest" else self._current(f, dt_util.utcnow(), None)
                if current is None:
                    reason = "superseded"
                    # Nothing reached the destination. Do not charge a newer
                    # report for this reservation's burst slot or cooldown.
                    key = f"{p.id}:{incident}"
                    self.ledger.pop(key, None)
                    self.ledger.pop(f"{key}:kind:{f.kind}", None)
                    self.readings.pop(key, None)
                    # Only one dispatch can own the destination at a time.
                    self.reservations[p.id] = self.reservations.get(p.id, [])[:-1]
                else:
                    payload = render(p, current, _local(p, now), entry.runtime_data.uses_metric)
                    reason = await self.send(p, payload, incident)
            if self.profiles.get(p.id) == p:
                self._decision(p, incident, dt_util.utcnow().timestamp(), reason, f.kind)
        finally:
            self.running.discard(p.destination)

    async def send(self, p: Profile, payload: dict[str, str], thread: str) -> str:
        """An accepted service call is not a receipt. Never retry an uncertain send."""
        if p.destination not in self.destinations():
            return "target_missing"
        domain, service, data = _command(p.destination, payload, thread, p.language == "es")
        try:
            async with asyncio.timeout(10):
                await self.hass.services.async_call(
                    domain, service, data, blocking=True, context=Context(user_id=p.owner)
                )
        except TimeoutError:
            return "uncertain"
        except Exception:
            # Destination integrations may expose secrets in their exception messages.
            return "failed"
        return "accepted"

    def _digest(self, p: Profile, now: datetime) -> None:
        """Use a local date key so a repeated hour cannot send two summaries."""
        local = _local(p, now)
        due = f"{p.id}:digest:{local.date()}"
        clock = local.strftime("%H:%M")
        prior = _local(p, self.last_tick) if self.last_tick else local
        # Crossing a spring-forward gap advances a skipped time once. A
        # restart at noon does not send the morning digest retroactively.
        passed = prior.date() == local.date() and prior.strftime("%H:%M") < p.digest < clock
        wait = p.id + ":waiting"
        if due in self.ledger or not (clock == p.digest or passed or wait in self.ledger):
            return
        if (
            p.permitted(local) == "quiet_hold"
            or p.destination in self.running
            or self._burst(p, now.timestamp())
        ):
            self.ledger.setdefault(wait, now.timestamp() + 86400)
            return
        self.ledger.pop(wait, None)
        self.ledger[due] = now.timestamp() + RETENTION
        self._release(p, now, True)

    def _current(self, f: Fact, now: datetime, indexes: Indexes | None) -> Fact | None:
        """Refresh heartbeat fields and remove obsolete transitions from a pending batch."""
        from ..coordinator import _has_changed
        from ..summaries import is_recent

        entry = self.entries.get(f.scope)
        if (
            not entry
            or not entry.runtime_data.last_update_success
            or not (feed := entry.runtime_data.get_feed(f.source))
        ):
            return None
        if f.kind == "feed_failed":
            return None if feed.is_available else f
        if not feed.is_available or f.record is None:
            return f if feed.is_available else None
        current = _lookup(feed.matches, (f.scope, f.source), f.record.identifier, indexes)
        if f.kind in {"removed", "left_scope"}:
            # The last matched record describes what disappeared. Its ID must
            # stay absent locally, and statewide presence determines the reason.
            if current:
                return None
            statewide = _lookup(
                feed.snapshot.records, (f.scope, f.source + ":all"), f.record.identifier, indexes
            )
            return f if bool(statewide) == (f.kind == "left_scope") else None
        if not current or _has_changed(f.record, current):
            return None
        if f.category in {"weather", "plow"} and (
            is_recent(current, now, entry.options) == (f.kind == "stale")
        ):
            return None
        phase = get_report_phase(current, now)
        if f.kind == "starting_soon" and phase != "scheduled":
            return None
        if f.kind == "window_started" and phase != "within_published_window":
            return None
        if f.kind == "window_ended" and phase == "within_published_window":
            return None
        return replace(f, record=current, phase=phase)

    def _release(self, p: Profile, now: datetime, digest: bool = False) -> None:
        """Reconcile held notifications against fresh reports before releasing them."""
        pending = []
        indexes: Indexes = {}
        for key, (fact, _) in tuple(self.holds.items()):
            if not key.startswith(p.id + ":"):
                continue
            reason = self.reason(p, fact, now)
            if reason == "quiet_hold":
                continue
            self.holds.pop(key)
            if reason == "eligible" and (valid := self._current(fact, now, indexes)):
                pending.append(valid)
        overflow = self.ledger.pop(p.id + ":overflow", None)
        if digest and p.only_changes and not pending and not overflow:
            return
        if digest or overflow or len(pending) > 1:
            count = len(pending)
            message = f"{count} cambios" if p.language == "es" else f"{count} changes"
            if overflow:
                message += " +"
            # Use current complete counts, even when there were no changes.
            scopes = [self.entries[s] for s in p.scopes if s in self.entries]
            if not scopes:
                return
            for entry in scopes:
                feed = entry.runtime_data.get_feed("events")
                if feed and feed.is_available:
                    total = str(len(feed.matches))
                else:
                    total = "sin datos" if p.language == "es" else "unavailable"
                message += (" · Eventos " if p.language == "es" else " · Events ") + total
            if closed := sum(f.is_closed for f in pending if f.category == "closure"):
                message += (
                    " · Cierres reportados " if p.language == "es" else " · Reported closures "
                ) + str(closed)
            self.offer(p, Fact(scopes[0].entry_id, message, None, "digest"), now, deferred=True)
        elif pending:
            self.offer(p, pending[0], now, deferred=True)

    async def tick(self, now: datetime) -> None:
        """Evaluate current reminders and outstanding work at local minute boundaries."""
        self.prune(now.timestamp())
        if self.last_tick and now - self.last_tick > timedelta(minutes=2):
            self.last_tick = None
        for p in tuple(self.profiles.values()):
            if not p.enabled:
                continue
            if p.digest:
                self._digest(p, now)
            elif p.destination not in self.running and not self._burst(p, now.timestamp()):
                self._release(p, now)
            if "scheduled" not in p.triggers or not p.lead:
                continue
            for scope in p.scopes:
                entry = self.entries.get(scope)
                if entry is None:
                    continue
                for source in ("events", "alerts"):
                    if not (feed := entry.runtime_data.get_feed(source)) or not feed.is_available:
                        continue
                    due = await self.hass.async_add_executor_job(_upcoming, scope, feed.matches, p.lead, now)
                    if (
                        self.profiles.get(p.id) == p
                        and self.entries.get(scope) is entry
                        and entry.runtime_data.get_feed(source) is feed
                    ):
                        for f in due:
                            if p.matches(f):
                                self.offer(p, f, now)
        self.last_tick = now
