# Copyright 2026 - Foobucket

"""Track material changes, including time boundaries beyond the individual entity cap."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from itertools import chain
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.util.hass_dict import HassKey

from .coordinator import REPORT_EVENT_LIMIT, ScopeFeed, _has_changed
from .definitions import DOMAIN
from .notifications import async_notify
from .records import TrafficRecord, read_flag
from .reports import ReportWindow, get_public_value, get_report_phase
from .summaries import FRESHNESS, Trip, closures, is_recent, next_age_change, updated, winter

if TYPE_CHECKING:
    from . import UdotConfigEntry

TRAFFIC_CHANGE = f"{DOMAIN}_traffic_change"
SIGNAL = f"{DOMAIN}_summary_"
_WATCHED = {"events", "alerts", "roadconditions", "forecast", "messagesigns", *FRESHNESS}
_IMPORTANT = {"closure_reported", "closure_escalated", "priority_raised"}
_FLAGS = {"events": "is_full_closure", "alerts": "high_importance"}
_RESULTS: HassKey[dict[str, dict[str, Any]]] = HassKey(f"{DOMAIN}_results")


@dataclass(frozen=True, slots=True)
class _Change:
    """Keep the richer in-memory payload separate from the public event."""

    source: str
    kind: str
    after_gap: bool
    record: TrafficRecord | None = None
    previous: bool | None = None
    current: bool | None = None
    phase: str = "unknown"
    window: tuple[datetime, datetime] | None = None


@dataclass(slots=True)
class _State:
    """Last complete matches and the instant when their phases were evaluated."""

    good: dict[str, ScopeFeed] = field(default_factory=dict)
    missing: set[str] = field(default_factory=set)
    phases: dict[tuple[str, str], str] = field(default_factory=dict)
    readings: dict[str, Any] = field(default_factory=dict)
    deadlines: dict[str, datetime] = field(default_factory=dict)
    ages: dict[str, int] = field(default_factory=dict)
    active: dict[tuple[str, str], tuple[datetime, datetime]] = field(default_factory=dict)

    @property
    def due(self) -> datetime | None:
        """Maintain just one timer for all matched events and aging measurements."""
        return min(self.deadlines.values(), default=None)

    def schedule(self, source: str, instant: datetime | None) -> None:
        """Retain the first outstanding boundary per source."""
        if instant and instant <= self.deadlines.get(source, instant):
            self.deadlines[source] = instant


def _kind(
    old: TrafficRecord | None,
    record: TrafficRecord,
    before: bool | None,
    flag: bool | None,
    prior: str,
    phase: str,
    prior_windows: tuple[ReportWindow, ...] = (),
    windows: tuple[ReportWindow, ...] = (),
) -> str | None:
    """Prefer new safety-relevant reports over ordinary edits or schedule changes."""
    if record.source == "events":
        if flag and not before:
            return "closure_reported" if old is None else "closure_escalated"
        if before and flag is False:
            return "closure_withdrawn"
    if old is None:
        return "added"
    if record.source == "alerts" and before is not None and flag != before and flag is not None:
        return "priority_raised" if flag else "priority_lowered"
    if record.source in FRESHNESS:
        if phase == "stale":
            return "stale" if prior == "recent" else None
        if prior != phase or updated(record) != updated(old):
            return "updated"
    if record.source in _FLAGS:
        # A change to the title or lane notes alone is a report edit.
        if prior_windows is not windows and {(w.start, w.end) for w in prior_windows} != {
            (w.start, w.end) for w in windows
        }:
            return "schedule_changed"
        if phase != prior:
            if phase == "within_published_window":
                return "window_started"
            if prior == "within_published_window":
                return "window_ended"
    if _has_changed(old, record):
        return "closure_updated" if record.source == "events" and flag else "updated"
    return None


def _evaluate(trip: Trip, previous: _State, now: datetime) -> tuple[_State, list[_Change]]:
    """Diff complete snapshots off the event loop. Keep healthy baselines during gaps."""
    state = _State(previous.good.copy(), phases=previous.phases.copy())
    state.active = previous.active.copy()
    state.readings = previous.readings.copy()
    state.ages = dict(trip.options.get("freshness_minutes", {}))
    observations = {}
    changes = []
    for source, feed in trip.feeds.items():
        old = previous.good.get(source)
        gap = source in previous.missing
        if not feed.is_available:
            state.missing.add(source)
            if source in FRESHNESS:
                observations[source] = feed
            if source == "events":
                state.readings.pop("closures_in_window", None)
                state.readings.pop("next_closure", None)
            if old and not gap:
                changes.append(_Change(source, "feed_failed", False))
            continue
        state.good[source] = feed
        if old and gap:
            changes.append(_Change(source, "feed_recovered", True))
        if source not in _WATCHED:
            continue
        due = previous.deadlines.get(source)
        if (
            old
            and not gap
            and old.matches is feed.matches
            and (not due or now < due)
            and state.ages.get(source) == previous.ages.get(source)
        ):
            state.schedule(source, due)
            continue
        if source in FRESHNESS:
            observations[source] = feed
        if source == "events":
            totals = closures(feed.matches, now, schedule=feed.schedule)
            state.readings["closures_in_window"] = {
                "value": totals["within_published_window"],
                "unknown_timing": totals["unknown"],
                "unknown_flags": totals["unknown_flags"],
            }
            state.readings["next_closure"] = {
                "value": datetime.fromisoformat(totals["next_start"]) if totals["next_start"] else None,
                "record_id": totals["next_record_id"],
            }
        unseen = {r.identifier: r for r in old.matches} if old else {}
        attr = _FLAGS.get(source, "")
        for record in feed.matches:
            key = source, record.identifier
            prior = unseen.pop(record.identifier, None)
            phase = "unknown"
            windows: tuple[ReportWindow, ...] = ()
            before_windows: tuple[ReportWindow, ...] = ()
            if source in _FLAGS:
                windows = feed.schedule(record)
                before_windows = old.schedule(prior) if old and prior else ()
                phase = get_report_phase(record, now, windows=windows)
                state.active.pop(key, None)
                for w in windows:
                    state.schedule(source, w.start if now < w.start else w.end if now < w.end else None)
                    if w.start <= now < w.end:
                        state.active[key] = (w.start, w.end)
            elif source in FRESHNESS:
                phase = "recent" if is_recent(record, now, trip.options) else "stale"
                state.schedule(source, next_age_change(record, now, trip.options))
            state.phases[key] = phase
            if not old or (phase == "stale" and prior is None):
                continue
            before = read_flag(prior.attributes.get(attr)) if prior else None
            flag = read_flag(record.attributes.get(attr))
            if kind := _kind(
                prior,
                record,
                before,
                flag,
                previous.phases.get(key, "unknown"),
                phase,
                before_windows,
                windows,
            ):
                interval = None
                if kind == "window_started":
                    interval = state.active[key]
                elif kind == "window_ended":
                    # Keep the last observed interval, even if another window
                    # began and ended unseen during a provider outage.
                    interval = previous.active[key]
                changes.append(_Change(source, kind, gap, record, before, flag, phase, interval))
        if unseen:
            statewide = {r.identifier for r in feed.snapshot.records} if source in _FLAGS else set()
            for identifier, retired in unseen.items():
                state.phases.pop((source, identifier))
                state.active.pop((source, identifier), None)
                if source in _FLAGS:
                    kind = "left_scope" if identifier in statewide else "removed"
                    changes.append(
                        _Change(source, kind, gap, retired, read_flag(retired.attributes.get(attr)))
                    )
    if observations:
        state.readings.update(winter(replace(trip, feeds=observations), now))
    # Prioritize newly reported closures even if hundreds of unrelated changes arrived first.
    changes.sort(key=lambda change: change.kind not in _IMPORTANT)
    return state, changes


def reading(entry: UdotConfigEntry, key: str) -> Mapping[str, Any]:
    """Return a cached summary, initially unknown until the first projection finishes."""
    result: Mapping[str, Any] = (
        entry.runtime_data.hass.data.get(_RESULTS, {}).get(entry.entry_id, {}).get(key, {})
    )
    return result


@callback
def _publish(hass: HomeAssistant, entry_id: str, changes: list[_Change], now: datetime) -> None:
    """Send bounded, location-free change events for automation listeners."""
    overflow = (
        [_Change(changes[REPORT_EVENT_LIMIT].source, "overflow", False)]
        if len(changes) > REPORT_EVENT_LIMIT
        else []
    )
    for change in chain(changes[:REPORT_EVENT_LIMIT], overflow):
        record = change.record
        hass.bus.async_fire(
            TRAFFIC_CHANGE,
            {
                "schema_version": 1,
                "config_entry_id": entry_id,
                "source": change.source,
                "record_id": get_public_value(record.identifier) if record else None,
                "kind": change.kind,
                "previous_flag": change.previous,
                "current_flag": change.current,
                "phase": change.phase,
                "after_gap": change.after_gap,
                "evaluated_at": now.isoformat(),
                "updated_at": stamp.isoformat() if record and (stamp := updated(record)) else None,
                "skipped": len(changes) - REPORT_EVENT_LIMIT if change.kind == "overflow" else 0,
            },
        )


async def _deliver(
    hass: HomeAssistant, entry_id: str, changes: list[_Change], obsolete: Callable[[], bool]
) -> None:
    """Consider all changes for personal rules, even beyond the public event budget."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + 0.003
    for index, change in enumerate(changes):
        # Each change can fan out to 32 profiles. Keep the loop responsive
        # under heavy delivery policies as well as ordinary 25-record batches.
        if index and (index % 25 == 0 or loop.time() >= deadline):
            await asyncio.sleep(0)
            if obsolete():
                return
            deadline = loop.time() + 0.003
        async_notify(
            hass,
            entry_id,
            change.source,
            change.record,
            change.kind,
            change.phase,
            change.after_gap,
            change.window,
        )


@callback
def async_setup_changes(hass: HomeAssistant, entry: UdotConfigEntry) -> None:
    """Serialize projections for this scope and replace pending work on newer evidence."""
    entry_id = entry.entry_id
    coordinator = entry.runtime_data
    cache = hass.data.setdefault(_RESULTS, {})
    state = _State()
    cancel: Callable[[], None] | None = None
    pending = running = stopped = False

    @callback
    def clear_timer() -> None:
        """Invalidate a previously scheduled transition."""
        nonlocal cancel
        if cancel:
            cancel()
            cancel = None

    @callback
    def stop() -> None:
        """Prevent a late worker from publishing after unload."""
        nonlocal stopped
        stopped = True
        clear_timer()
        cache.pop(entry_id, None)

    def obsolete() -> bool:
        """A new refresh cannot discard an already committed notification batch.

        Stop only on unload. The next projection will include any new evidence,
        and delivery checks each target and the current report again before sending.
        """
        return stopped or coordinator.unloading

    async def project() -> None:
        """Publish only a current projection and coalesce listeners during evaluation."""
        nonlocal state, running, pending, cancel
        try:
            while pending and not stopped:
                pending = False
                now = datetime.now(UTC)
                trip = Trip(coordinator.data, coordinator.scope, entry.options, False)
                result, changes = await hass.async_add_executor_job(_evaluate, trip, state, now)
                if pending or stopped or coordinator.unloading or not coordinator.last_update_success:
                    continue
                clear_timer()
                if state.readings != result.readings:
                    cache[entry_id] = result.readings
                    async_dispatcher_send(hass, SIGNAL + entry_id)
                state = result
                if state.due:
                    cancel = async_track_point_in_utc_time(hass, schedule, state.due)
                _publish(hass, entry_id, changes, now)
                await _deliver(hass, entry_id, changes, obsolete)
        finally:
            running = False

    @callback
    def schedule(_now: datetime | None = None) -> None:
        """Recompute on complete and failed refreshes and at local deadlines."""
        nonlocal running, pending
        pending = True
        if not running:
            running = True
            entry.async_create_task(hass, project(), "UDOT traffic changes")

    entry.async_on_unload(stop)
    entry.async_on_unload(coordinator.async_add_listener(schedule))
    schedule()
