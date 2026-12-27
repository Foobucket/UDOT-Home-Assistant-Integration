# Copyright 2026 - Foobucket
"""Project statewide feeds into a location, radius or route and publish changes."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from itertools import chain
from types import MappingProxyType

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from . import notifications
from .definitions import DOMAIN
from .gateway import AuthError, FeedSnapshot
from .names import LabelKey, selected_labels
from .records import TrafficRecord
from .reports import ReportWindow, get_public_value, get_report_windows, get_source_flag
from .runtime import GatewayLease
from .scope import Scope
from .units import uses_metric

_LOGGER = logging.getLogger(__name__)
REPORT_CHANGED = f"{DOMAIN}_report_changed"
REPORT_OVERFLOW = f"{DOMAIN}_report_changes_skipped"
REPORT_EVENT_LIMIT = 200
_EVENT_SOURCES = ("events", "alerts")
_CLOCK_FIELDS = {"last_updated", "last_update", "last_updated_time", "reported"}


@dataclass(frozen=True, slots=True, eq=False)
class ScopeFeed:
    """All matches drive counts and actions. Only selected records create entities."""

    snapshot: FeedSnapshot
    matches: tuple[TrafficRecord, ...]
    selected: tuple[TrafficRecord, ...]
    selected_by_id: Mapping[str, TrafficRecord]
    labels: Mapping[LabelKey, str] = field(default_factory=dict)
    windows: tuple[tuple[TrafficRecord, ReportWindow], ...] = ()
    boundaries: tuple[datetime, ...] = ()
    baseline: Mapping[str, TrafficRecord] | None = None
    transitions: tuple[tuple[TrafficRecord, str], ...] = ()
    overflow: int = 0
    schedules: Mapping[str, tuple[ReportWindow, ...]] = field(default_factory=dict)

    def schedule(self, record: TrafficRecord) -> tuple[ReportWindow, ...]:
        """Reuse even an empty schedule, or resolve a standalone, unindexed record."""
        result = self.schedules.get(record.identifier)
        return get_report_windows(record) if result is None else result

    @property
    def is_available(self) -> bool:
        """A complete source snapshot can support scoped totals and all-clear states."""
        return self.snapshot.is_available


def _project(
    scope: Scope, snapshots: Mapping[str, FeedSnapshot], previous: Mapping[str, ScopeFeed]
) -> dict[str, ScopeFeed]:
    """Reuse unchanged selections across scope refreshes, off the event loop."""
    result: dict[str, ScopeFeed] = {}
    for source, snapshot in snapshots.items():
        prior = previous.get(source)
        if prior is not None and prior.snapshot.records is snapshot.records:
            # A cache hit or an unsuccessful poll cannot change geographic membership.
            if prior.snapshot is snapshot:
                result[source] = prior
            else:
                reused = replace(prior, snapshot=snapshot, transitions=(), overflow=0)
                result[source] = (
                    _with_changes(reused, prior)
                    if source in _EVENT_SOURCES and not prior.is_available
                    else reused
                )
            continue
        matches, selected = scope.project(source, snapshot.records)
        schedules = {}
        windows: tuple[tuple[TrafficRecord, ReportWindow], ...] = ()
        if source in _EVENT_SOURCES:
            old = {r.identifier: r for r in prior.matches} if prior else {}
            rows: list[tuple[TrafficRecord, ReportWindow]] = []
            for record in matches:
                key = record.identifier
                previous_windows = prior.schedule(record) if prior and old.get(key) == record else None
                schedules[key], pairs = snapshot.schedule_index(record, previous_windows)
                rows.extend(pairs)
            # Stable sorts on existing fields avoid allocating a second tuple
            # per dated restriction in each overlapping scope.
            rows.sort(key=lambda pair: pair[0].identifier)
            rows.sort(key=lambda pair: pair[0].title)
            rows.sort(key=lambda pair: pair[1].end)
            rows.sort(key=lambda pair: pair[1].start)
            windows = tuple(rows)
        boundaries = tuple(sorted({day for _, w in windows for day in (w.start, w.end)}))
        current = ScopeFeed(
            snapshot,
            matches,
            selected,
            MappingProxyType({r.identifier: r for r in selected}),
            selected_labels(selected),
            windows,
            boundaries,
            schedules=MappingProxyType(schedules),
        )
        result[source] = _with_changes(current, prior) if source in _EVENT_SOURCES else current
    return result


def _has_changed(old: TrafficRecord, new: TrafficRecord) -> bool:
    """Ignore provider heartbeat changes that leave the published report intact."""
    if old is new or old == new:
        return False
    if (old.title, old.geometry, old.roadway, old.direction, old.latitude, old.longitude) != (
        new.title,
        new.geometry,
        new.roadway,
        new.direction,
        new.latitude,
        new.longitude,
    ):
        return True
    return any(
        old.attributes.get(key) != new.attributes.get(key)
        for key in (old.attributes.keys() | new.attributes.keys()) - _CLOCK_FIELDS
    )


def _with_changes(feed: ScopeFeed, prior: ScopeFeed | None) -> ScopeFeed:
    """Compare against the last complete scoped set in the projection worker."""
    previous = prior.baseline if prior else None
    if not feed.is_available:
        return replace(feed, baseline=previous)
    matches = {record.identifier: record for record in feed.matches}
    if previous is None:
        return replace(feed, baseline=MappingProxyType(matches))

    # A departure from the scope need not be a statewide withdrawal.
    departures = previous.keys() - matches.keys()
    statewide = {r.identifier for r in feed.snapshot.records} if departures else set()
    arrivals = (
        (r, "added" if key not in previous else "updated")
        for key, r in matches.items()
        if key not in previous or _has_changed(previous[key], r)
    )
    exits = (
        (previous[key], "left_scope" if key in statewide else "removed")
        for key in previous
        if key in departures
    )
    transitions: list[tuple[TrafficRecord, str]] = []
    overflow = 0
    for change in chain(arrivals, exits):
        if len(transitions) < REPORT_EVENT_LIMIT:
            transitions.append(change)
        else:
            overflow += 1
    return replace(
        feed, baseline=MappingProxyType(matches), transitions=tuple(transitions), overflow=overflow
    )


class TrafficCoordinator(DataUpdateCoordinator[dict[str, ScopeFeed]]):
    """Poll on HA's clock while the gateway decides which statewide feeds are due."""

    @property
    def uses_metric(self) -> bool:
        """Resolve public units for this scope without changing the shared feed cache."""
        return self.config_entry is not None and uses_metric(self.hass, self.config_entry.options)

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        lease: GatewayLease,
        scope: Scope,
        sources: tuple[str, ...],
    ) -> None:
        """Keep selection state local to this entry while sharing the provider cache."""
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=timedelta(minutes=1),
            always_update=False,
        )
        self.scope = scope
        self.sources = sources
        self.lease = lease
        self._force = False
        self.unloading = False
        self.needs_initial_refresh = False
        self._last_diff: dict[str, FeedSnapshot] = {}
        self._remaining_events = REPORT_EVENT_LIMIT
        self._omitted = 0
        self._interim = False

    @property
    def is_interim(self) -> bool:
        """True during delivery to listeners before the remaining requests settle."""
        return self._interim

    def get_feed(self, source: str) -> ScopeFeed | None:
        """Read the last projection for one enabled feed."""
        return self.data.get(source) if self.data else None

    def get_last_success(self, source: str) -> datetime | None:
        """Return the time of the last complete provider response."""
        feed = self.get_feed(source)
        return feed.snapshot.last_success if feed else None

    async def async_force_refresh(self) -> None:
        """Coalesce repeated button presses through HA's refresh debouncer."""
        self._force = True
        await self.async_request_refresh()

    async def _initial_snapshots(self) -> dict[str, FeedSnapshot]:
        """Reuse fresh shared data or probe until the first complete source is ready."""
        gateway = self.lease.gateway
        fresh = gateway.get_fresh_sources(self.sources)
        waiting = FeedSnapshot(error="Waiting for the first UDOT update")
        snapshots = dict.fromkeys(self.sources, waiting)
        snapshots.update(gateway.get_snapshots(fresh))
        if not fresh:
            # Keep alerts first when possible because credential validation reads it.
            for source in sorted(self.sources, key=lambda key: key != "alerts"):
                snapshots.update(await gateway.async_refresh((source,)))
                if snapshots[source].is_available:
                    break
        self.needs_initial_refresh = any(snapshot is waiting for snapshot in snapshots.values())
        return snapshots

    async def _async_update_data(self) -> dict[str, ScopeFeed]:
        """Update each feed independently and publish its health through outages."""
        force, self._force = self._force, False
        self._remaining_events, self._omitted = REPORT_EVENT_LIMIT, 0
        try:
            if not self.data:
                snapshots = await self._initial_snapshots()
            else:
                entry = self.config_entry
                assert entry is not None
                departing = notifications.upcoming_departure(self.hass, entry.entry_id, datetime.now(UTC))
                # Core serializes refreshes. Tie the child batch to the entry so
                # its quota tickets and pending HTTP requests cancel on unload.
                snapshots = await entry.async_create_background_task(
                    self.hass,
                    self.lease.gateway.async_refresh(
                        self.sources, force=force, departure=departing, publish=self._async_ready
                    ),
                    "UDOT feed refresh",
                )
                return await self._async_project_current(snapshots)
        except AuthError:
            raise ConfigEntryAuthFailed(translation_domain=DOMAIN, translation_key="invalid_auth") from None

        if not any(s.is_available for s in snapshots.values()):
            # HA will retry the initial setup. One healthy feed is enough for partial service.
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="no_sources")
        self._log_health(snapshots)
        return await self.hass.async_add_executor_job(_project, self.scope, snapshots, {})

    async def _async_ready(self, snapshots: dict[str, FeedSnapshot]) -> None:
        """Commit a ready subset without restarting the coordinator's poll timer."""
        updated = await self._async_project_current(snapshots)
        if updated is not self.data and self.last_update_success and not self.unloading:
            self.data = updated
            self._interim = True
            try:
                self.async_update_listeners()
            finally:
                self._interim = False

    async def _async_project_current(self, snapshots: dict[str, FeedSnapshot]) -> dict[str, ScopeFeed]:
        """Never publish an older generation across a worker or shared-key refresh."""
        gateway = self.lease.gateway
        while not self.unloading:
            changed = {k: v for k, v in snapshots.items() if self.data[k].snapshot is not v}
            if not changed:
                break
            result = await self.hass.async_add_executor_job(_project, self.scope, changed, self.data)
            if self.unloading:
                break
            current = gateway.publishable_snapshots(snapshots)
            if all(current[k] is v for k, v in snapshots.items()):
                self._log_health(changed)
                return self.data | result
            snapshots = current
        return self.data

    def _log_health(self, snapshots: Mapping[str, FeedSnapshot]) -> None:
        """Log transitions only after the candidate has been verified."""
        for key, snapshot in snapshots.items():
            prior = self.get_feed(key)
            if prior and (prior.snapshot.is_available, prior.snapshot.error) == (
                snapshot.is_available,
                snapshot.error,
            ):
                continue
            if (
                snapshot.is_available
                and prior
                and prior.snapshot.error != "Waiting for the first UDOT update"
            ):
                _LOGGER.info("UDOT %s feed recovered", key)
            elif not snapshot.is_available and snapshot.error != "Waiting for the first UDOT update":
                _LOGGER.warning("UDOT %s feed unavailable: %s", key, snapshot.error)

    @callback
    def async_publish_report_changes(self) -> None:
        """Keep a healthy baseline through outages. Never announce first-load records."""
        if not self.last_update_success or self.config_entry is None:
            return
        for source in _EVENT_SOURCES:
            feed = self.get_feed(source)
            if not feed or not feed.is_available:
                continue
            last = self._last_diff.get(source)
            self._last_diff[source] = feed.snapshot
            if last is not None and last.records is feed.snapshot.records:
                continue
            self._omitted += feed.overflow
            for record, kind in feed.transitions:
                if self._remaining_events == 0:
                    self._omitted += 1
                    continue
                self._remaining_events -= 1
                key = record.identifier
                flag = "is_full_closure" if source == "events" else "high_importance"
                self.hass.bus.async_fire(
                    REPORT_CHANGED,
                    {
                        "config_entry_id": self.config_entry.entry_id,
                        "source": source,
                        "record_id": key,
                        "change": kind,
                        "title": get_public_value(record.title)[:255],
                        "roadway": get_public_value(record.roadway),
                        "direction": get_public_value(record.direction),
                        flag: get_source_flag(record.attributes.get(flag)),
                    },
                )
        if self._omitted and not self._interim:
            self.hass.bus.async_fire(
                REPORT_OVERFLOW,
                {
                    "config_entry_id": self.config_entry.entry_id,
                    "skipped": self._omitted,
                },
            )
            self._omitted = 0
