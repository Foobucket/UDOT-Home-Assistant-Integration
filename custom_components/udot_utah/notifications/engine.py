# Copyright 2026 - Foobucket
"""Per-installation notification scheduling, deduplication and dispatch."""

from __future__ import annotations

import asyncio
import secrets
from collections import deque
from collections.abc import Callable
from dataclasses import asdict, replace
from datetime import datetime, timedelta
from hashlib import sha256
from typing import TYPE_CHECKING, Any

from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from ..definitions import DOMAIN, FEEDS
from ..records import TrafficRecord
from ..reports import get_report_phase, get_report_windows
from .policy import PERSISTENT, Fact, Profile, schedule_zone
from .recovery import Pending, match_pending
from .render import ScopeRows, digest_text, render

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


def _crossed(target: str, prior: datetime, local: datetime) -> bool:
    """Fire a skipped spring-forward time on the first observed minute after the gap."""
    clock = local.strftime("%H:%M")
    return clock == target or (prior.date() == local.date() and prior.strftime("%H:%M") < target < clock)


def next_times(p: Profile, now: datetime) -> list[str]:
    """Find the next three eligible days. Iterate in UTC across repeated or skipped hours."""
    times: list[str] = []
    day = None
    moment = now.replace(second=0, microsecond=0)
    delta = timedelta(minutes=1)
    local = _local(p, moment)
    reminder = p.reminder_time
    # This bounded preview runs in a worker. It reads no Home Assistant state.
    for _ in range(23 * 1440):
        moment += delta
        prior, local = local, _local(p, moment)
        if local.date() == day:
            continue
        leaving = _crossed(reminder, prior, local)
        scheduled = (not p.digest and not p.departure) or (
            p.digest_on(local) and _crossed(p.digest, prior, local)
        )
        if (leaving and p.permitted(local, departure=True) == "eligible") or (
            scheduled and p.permitted(local) == "eligible"
        ):
            day = local.date()
            times.append(local.strftime("%Y-%m-%d %H:%M %Z"))
            if len(times) == 3:
                break
    return times


def trip_link(entry_id: str) -> str:
    """Local navigation hint only. The destination still requires administrator access."""
    return sha256(entry_id.encode()).hexdigest()[:24]


def _command(
    destination: str,
    payload: dict[str, str],
    thread: str,
    es: bool,
    buttons: str = "review",
    review: str = "",
    trip: str = "",
) -> tuple[str, str, Object]:
    """Only allow fixed integrations or a deliberately named local adapter script."""
    domain, service = destination.split(".", 1)
    data: Object = dict(payload)
    if destination == PERSISTENT:
        data["notification_id"] = f"udot_{thread}"
    elif domain == "notify" and service.startswith("mobile_app_"):
        # The fragment selects a recent decision. It never grants authorization.
        uri = "/udot-utah?notifications=1"
        target_trip = f"#trip={trip_link(trip)}" if trip else ""
        links = []
        if buttons.startswith("controls") and review:
            for intent, title in (
                ("snooze", "Posponer" if es else "Snooze"),
                ("ack", "Confirmar" if es else "Acknowledge"),
            ):
                links.append((title, f"{uri}#review={review}&intent={intent}"))
        if buttons in {"travel", "controls_route"}:
            links.append(("Ruta" if es else "Route", "/udot-utah?routes=1" + target_trip))
        if buttons in {"travel", "controls_camera"}:
            links.append(("Cámaras" if es else "Cameras", "/udot-utah?cameras=1" + target_trip))
        if not links or buttons == "travel":
            links.append(("Revisar" if es else "Review", uri))
        data["data"] = {
            "tag": f"udot_{thread}",
            "url": uri,
            "clickAction": uri,
            "actions": [
                {"action": "URI", "uri": target, "title": title, "authenticationRequired": True}
                for title, target in links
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
        self.pending: dict[str, Pending] = {}
        self.presence: dict[str, bool] = {}
        self.arrivals: dict[str, float] = {}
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
        self.pending = {key: Pending(**row) for key, row in data.get("pending", {}).items()}
        self.prune(dt_util.utcnow().timestamp())

    def snapshot(self) -> Object:
        """Serialize only explicit configuration and bounded, pseudonymous history."""
        return {
            "profiles": [asdict(p) for p in self.profiles.values()],
            "ledger": dict(self.ledger),
            "readings": dict(self.readings),
            "reservations": {pid: list(stamps) for pid, stamps in self.reservations.items()},
            "decisions": list(self.decisions),
            "pending": {key: asdict(row) for key, row in self.pending.items()},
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
        self.pending = {k: row for k, row in self.pending.items() if row.expires > stamp}

    def clear_queue(self, pid: str) -> None:
        """Editing a rule invalidates all unsent notices and presence baselines."""
        self.holds = {k: v for k, v in self.holds.items() if not k.startswith(pid + ":")}
        self.pending = {k: v for k, v in self.pending.items() if not k.startswith(pid + ":")}
        self.presence.pop(pid, None)
        self.arrivals.pop(pid, None)
        for suffix in (":waiting", ":leaving", ":overflow"):
            self.ledger.pop(pid + suffix, None)
        for row in self.decisions:
            if row["profile_id"] == pid:
                row["action"] = ""

    def purge(self, pid: str) -> None:
        """Clear pending work when a profile is revoked or replaced."""
        self.profiles.pop(pid, None)
        self.reservations.pop(pid, None)
        self.readings = {k: v for k, v in self.readings.items() if not k.startswith(pid + ":")}
        self.ledger = {k: t for k, t in self.ledger.items() if not k.startswith(pid + ":")}
        self.clear_queue(pid)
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
                # A summary may describe unrelated incidents. It has no single
                # incident whose acknowledgement could safely affect later batches.
                "action": "" if kind == "digest" else secrets.token_hex(16),
            }
        )
        self.store.async_delay_save(self.snapshot, 5)

    def _home(self, p: Profile) -> bool | None:
        """Ignore unavailable states, and keep only the last home/away bit in memory."""
        state = self.hass.states.get(p.presence)
        if state is None or state.state in {"unavailable", "unknown"}:
            return None
        return state.state in {"on", "home"}

    def reason(self, p: Profile, f: Fact, now: datetime) -> str:
        """The same decision path drives previews, initial and deferred deliveries."""
        if not p.enabled:
            return "disabled"
        stamp = now.timestamp()
        if self.ledger.get(p.id + ":mute", 0) > stamp:
            return "muted"
        if f.kind != "digest" and self.ledger.get(f"{p.id}:snooze:{f.identity(p)}", 0) > stamp:
            return "snoozed"
        if p.helper and not self.hass.states.is_state(p.helper, "on"):
            return "helper_off"
        if p.presence and self._home(p) is not (p.presence_mode in {"home", "arrival"}):
            return "presence"
        return p.permitted(_local(p, now), departure=f.source == "departure")

    @callback
    def receive(self, fact: Fact, now: datetime) -> None:
        """Handle material changes before the blueprint's entity or briefing limits."""
        for p in self.profiles.values():
            if not p.enabled or fact.scope not in p.scopes:
                continue
            if (
                p.group
                and fact.kind == "left_scope"
                and fact.record
                and any(
                    scope != fact.scope
                    and (other := self.entries.get(scope))
                    and (feed := other.runtime_data.get_feed(fact.source))
                    and fact.record.identifier in (feed.baseline or {})
                    for scope in p.scopes
                )
            ):
                # Grouped reports leave the subscription only when they leave
                # the last matching trip. Use the existing complete-feed indexes.
                continue
            key = f"{p.id}:{fact.identity(p)}"
            self.pending.pop(key, None)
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
            elif fact.priority:
                self._decision(p, fact.identity(p), now.timestamp(), "filtered", fact.kind)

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
            and (not f.priority or p.escalation == "cooldown")
            # Every constituent already passed its own incident cooldown.
            # A second batch can contain entirely different reports.
            and f.kind not in {"digest", "removed", "left_scope", "closure_withdrawn"}
        ):
            return "cooldown"
        if p.digest and f.kind != "digest" and not (f.priority and p.escalation == "immediate"):
            return "digest"
        if p.destination in self.running or self._burst(p, stamp):
            return "queued"
        return "eligible"

    async def _checkpoint(self, p: Profile, key: str, f: Fact, expires: float) -> None:
        """Hash large geometry off the event loop. A newer notice or edit wins the race."""
        row = await self.hass.async_add_executor_job(Pending.capture, f, p.revision, expires)
        hold = self.holds.get(key)
        if row and hold and hold[0] is f and hold[1] == expires:
            self.pending[key] = row
            self.store.async_delay_save(self.snapshot, 5)

    def offer(self, p: Profile, f: Fact, now: datetime, *, deferred: bool = False) -> None:
        """Reserve the destination before starting a service call outside the coordinator."""
        stamp = now.timestamp()
        incident = f.identity(p)
        key = f"{p.id}:{incident}"
        reason = self.evaluate(p, f, now, deferred=deferred)
        if reason in {"queued", "quiet_hold", "digest"}:
            if (
                len(self.holds) + len(self.pending) < MAX_HOLDS
                or key in self.holds
                or len(self.holds.keys() | self.pending.keys()) < MAX_HOLDS
            ):
                self.holds[key] = (f, stamp + 86400)
                if p.recover:
                    self.hass.async_create_task(
                        self._checkpoint(p, key, f, stamp + 86400), "UDOT notification checkpoint"
                    )
            else:
                self.ledger[p.id + ":overflow"] = stamp + 86400
                reason = "overflow"
        if reason == "eligible":
            if len(self.ledger) > 4090:
                self.prune(stamp)
                if len(self.ledger) > 4090:
                    self._decision(p, incident, stamp, "capacity", f.kind)
                    return
            self.holds.pop(key, None)
            self.pending.pop(key, None)
            self.ledger[key] = stamp + p.cooldown * 60
            self.ledger[f"{key}:kind:{f.kind}"] = stamp + 30
            if signature := f.measurement():
                self.readings[key] = signature, stamp + RETENTION
            self.reservations.setdefault(p.id, []).append(stamp)
            self.running.add(p.destination)
            # Log the reservation first. Home Assistant may run an eager
            # service task to completion before async_create_task returns.
            self._decision(p, incident, stamp, reason, f.kind)
            token = self.decisions[-1]["action"]
            self.hass.async_create_task(self._dispatch(p, f, incident, now, token), "UDOT notification")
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

    def _digest_rows(self, p: Profile) -> ScopeRows:
        """Capture immutable matches and explicit gaps for every subscribed trip."""
        rows: ScopeRows = []
        for scope in p.scopes:
            entry = self.entries.get(scope)
            records = None
            if (
                entry
                and entry.runtime_data.last_update_success
                and (feed := entry.runtime_data.get_feed("events"))
                and feed.is_available
            ):
                records = feed.matches
            label = getattr(entry, "title", "") if p.trip_names else ""
            rows.append((label, records))
        return rows

    def _eligible_changes(self, p: Profile, f: Fact, now: datetime) -> tuple[int, ...]:
        """Track which changes still count, including reports outside the events feed."""
        indexes: Indexes = {}
        return tuple(
            i
            for i, change in enumerate(f.changes)
            if self.reason(p, change, now) == "eligible" and self._current(change, now, indexes) is not None
        )

    async def _summary(self, p: Profile, f: Fact, now: datetime) -> Fact | None:
        """Rebuild the batch after permission checks, including skipped and withdrawn changes."""
        eligible = self._eligible_changes(p, f, now)
        count = len(eligible)
        if (p.only_changes or f.changes) and not count and not f.overflow:
            return None
        if p.style == "private" or p.destination == PERSISTENT:
            return f
        rows = self._digest_rows(p)
        message = await self.hass.async_add_executor_job(digest_text, p, rows, count, f.overflow)
        # The coordinator can publish again while computing large per-trip totals.
        if any(old is not new for (_, old), (_, new) in zip(rows, self._digest_rows(p), strict=True)):
            return None
        if eligible != self._eligible_changes(p, f, dt_util.utcnow()):
            return None
        return replace(f, source=message)

    async def _dispatch(self, p: Profile, f: Fact, incident: str, now: datetime, review: str = "") -> None:
        """Use the currently authorized identity, handling slow targets independently."""
        try:
            if p.recover:
                # Commit the reservation and checkpoint removal before a service
                # can observe it. Never replay an ambiguous delivery after restart.
                try:
                    async with self.lock:
                        await self.store.async_save(self.snapshot())
                except OSError, HomeAssistantError:
                    self._decision(p, incident, now.timestamp(), "storage_failed", f.kind)
                    return
            user = await self.hass.auth.async_get_user(p.owner)
            entry = self.entries.get(f.scope)
            if self.profiles.get(p.id) != p or entry is None:
                return
            reason = "revoked"
            checked = dt_util.utcnow()
            if user and user.is_active and user.is_admin:
                reason = self.reason(p, f, checked)
            if reason == "eligible":
                # Both a large change batch and authorization can yield. A newer
                # refresh may have withdrawn this report while we were waiting.
                current = (
                    await self._summary(p, f, checked)
                    if f.kind == "digest"
                    else self._current(f, checked, None)
                )
                if self.profiles.get(p.id) != p or self.entries.get(f.scope) is not entry:
                    return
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
                    reason = self.reason(p, f, dt_util.utcnow())
                    if reason == "eligible":
                        payload = render(p, current, _local(p, checked), entry.runtime_data.uses_metric)
                        trip = "" if f.kind == "digest" and len(p.scopes) > 1 else f.scope
                        reason = await self.send(p, payload, incident, review, trip)
            if self.profiles.get(p.id) == p:
                self._decision(p, incident, dt_util.utcnow().timestamp(), reason, f.kind)
        finally:
            self.running.discard(p.destination)

    async def send(
        self, p: Profile, payload: dict[str, str], thread: str, review: str = "", trip: str = ""
    ) -> str:
        """An accepted service call is not a receipt. Never retry an uncertain send."""
        if p.destination not in self.destinations():
            return "target_missing"
        buttons = p.mobile_buttons
        if not trip or p.style == "private":
            # A test or household summary has no unique trip. Private messages
            # must not carry a stable, trip-specific navigation hint.
            buttons = "controls" if buttons.startswith("controls") else "review"
        domain, service, data = _command(
            p.destination, payload, thread, p.language == "es", buttons, review, trip
        )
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

    def _digest(self, p: Profile, now: datetime, *, departure: bool = False) -> None:
        """Use a local date key so a repeated hour cannot send two summaries."""
        local = _local(p, now)
        kind = "departure" if departure else "digest"
        target = p.reminder_time if departure else p.digest
        due = f"{p.id}:{kind}:{local.date()}"
        prior = _local(p, self.last_tick) if self.last_tick else local
        # Crossing a spring-forward gap advances a skipped time once. A
        # restart at noon does not send the morning digest retroactively.
        wait = p.id + (":leaving" if departure else ":waiting")
        if wait not in self.ledger:
            if due in self.ledger or not (
                _crossed(target, prior, local) and (departure or p.digest_on(local))
            ):
                return
            # Claim the scheduled date now. Delivery after midnight must not
            # consume the following night's reminder or repeat a folded hour.
            self.ledger[due] = now.timestamp() + RETENTION
            self.store.async_delay_save(self.snapshot, 5)
        allowed = self.reason(p, Fact(p.scopes[0], kind, None, "digest"), now)
        # A busy phone can delay an eligible summary, never a suppressed one.
        if allowed == "quiet_hold" or (
            allowed == "eligible" and (p.destination in self.running or self._burst(p, now.timestamp()))
        ):
            lifetime = p.departure_lead * 60 if departure else 86400
            self.ledger.setdefault(wait, now.timestamp() + lifetime)
            return
        if self.ledger.pop(wait, None) is not None:
            self.store.async_delay_save(self.snapshot, 5)
        self._release(p, now, True, departure=departure)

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

    def _release(self, p: Profile, now: datetime, digest: bool = False, *, departure: bool = False) -> None:
        """Reconcile held notifications against fresh reports before releasing them."""
        pending = []
        indexes: Indexes = {}
        for key, (fact, _) in tuple(self.holds.items()):
            if not key.startswith(p.id + ":"):
                continue
            if p.digest and not digest and not fact.priority:
                # Only immediate escalations can leave a daily or weekly digest early.
                continue
            reason = self.reason(p, fact, now)
            if reason == "quiet_hold":
                continue
            self.holds.pop(key)
            self.pending.pop(key, None)
            if reason == "eligible" and (valid := self._current(fact, now, indexes)):
                pending.append(valid)
            else:
                reason = "superseded" if reason == "eligible" else reason
                self._decision(p, fact.identity(p), now.timestamp(), reason, fact.kind)
        overflow = None if p.digest and not digest else self.ledger.pop(p.id + ":overflow", None)
        if digest and p.only_changes and not pending and not overflow:
            return
        if digest or overflow or len(pending) > 1:
            scopes = [self.entries[s] for s in p.scopes if s in self.entries]
            if not scopes:
                return
            fact = Fact(
                scopes[0].entry_id,
                "departure" if departure else "digest",
                None,
                "digest",
                changes=tuple(pending),
                overflow=bool(overflow),
            )
            self.offer(p, fact, now, deferred=True)
        elif pending:
            self.offer(p, pending[0], now, deferred=True)

    async def _restore(self, now: datetime) -> None:
        """Restore only still-matching, unsent notices from recent complete feeds."""
        groups: dict[tuple[str, str], dict[str, Pending]] = {}
        for key in self.pending.keys() - self.holds.keys():
            row = self.pending[key]
            groups.setdefault((row.scope, row.source), {})[key] = row
        for (scope, source), waiting in groups.items():
            entry = self.entries.get(scope)
            if (
                not entry
                or not entry.runtime_data.last_update_success
                or not (feed := entry.runtime_data.get_feed(source))
                or not feed.is_available
                or not (stamp := feed.snapshot.last_success)
                or not 0 <= (now - stamp).total_seconds() <= FEEDS[source].interval + 60
            ):
                continue
            matches = await self.hass.async_add_executor_job(match_pending, feed.matches, waiting)
            if self.entries.get(scope) is not entry or entry.runtime_data.get_feed(source) is not feed:
                continue
            for key, row in waiting.items():
                if self.pending.get(key) is not row:
                    continue
                pid, _, incident = key.partition(":")
                p = self.profiles.get(pid)
                fact = matches.get(key)
                if (
                    p
                    and p.enabled
                    and p.recover
                    and p.revision == row.revision
                    and fact
                    and p.matches(fact)
                    and fact.identity(p) == incident
                    and self.ledger.get(f"{key}:kind:{row.kind}", 0) <= now.timestamp()
                ):
                    self.holds[key] = (fact, row.expires)
                    self._decision(p, incident, now.timestamp(), "restored", row.kind)
                else:
                    self.pending.pop(key)

    def _presence_changed(self, p: Profile) -> bool:
        """A known transition can trigger a briefing. Startup and unavailable states cannot."""
        if not p.presence or p.presence_mode not in {"arrival", "departure"}:
            return False
        current = self._home(p)
        previous = self.presence.pop(p.id, None)
        if current is None:
            return False
        self.presence[p.id] = current
        return previous is not None and current != previous and current == (p.presence_mode == "arrival")

    async def tick(self, now: datetime) -> None:
        """Evaluate current reminders and outstanding work at local minute boundaries."""
        self.prune(now.timestamp())
        await self._restore(now)
        if self.last_tick and now - self.last_tick > timedelta(minutes=2):
            self.last_tick = None
        for p in tuple(self.profiles.values()):
            if not p.enabled:
                continue
            if p.digest:
                self._digest(p, now)
            if p.departure and not (
                p.reminder_time == p.digest
                and p.digest_on(_local(p, now))
                and p.permitted(_local(p, now)) == "eligible"
            ):
                self._digest(p, now, departure=True)
            # Remember a transition through quiet hours or a busy destination, never
            # across a restart. A later change of presence cancels the request.
            if self._presence_changed(p):
                self.arrivals[p.id] = now.timestamp() + 86400
            moved = self.arrivals.get(p.id, 0) > now.timestamp()
            if moved and (
                self.presence.get(p.id) is not (p.presence_mode == "arrival")
                or self.reason(p, Fact(p.scopes[0], "digest", None, "digest"), now)
                not in {"eligible", "quiet_hold"}
            ):
                self.arrivals.pop(p.id)
                moved = False
            if (
                (moved or not p.digest or p.escalation == "immediate")
                and p.destination not in self.running
                and not self._burst(p, now.timestamp())
                and p.permitted(_local(p, now)) != "quiet_hold"
            ):
                self.arrivals.pop(p.id, None)
                self._release(p, now, moved)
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
