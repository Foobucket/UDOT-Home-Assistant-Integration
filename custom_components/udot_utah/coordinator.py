# Copyright 2026 - Foobucket
"""Project statewide feeds into a location, radius or route and publish changes."""

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .definitions import DOMAIN
from .gateway import AuthError, FeedSnapshot
from .records import TrafficRecord
from .runtime import GatewayLease
from .scope import Scope

_LOGGER = logging.getLogger(__name__)
REPORT_CHANGED = f"{DOMAIN}_report_changed"
REPORT_OVERFLOW = f"{DOMAIN}_report_changes_skipped"
REPORT_EVENT_LIMIT = 200
_EVENT_SOURCES = ("events", "alerts")
_CLOCK_FIELDS = {"last_updated", "last_update", "last_updated_time", "reported"}


@dataclass(frozen=True, slots=True)
class ScopeFeed:
    """All matches drive counts and actions. Only selected records create entities."""

    snapshot: FeedSnapshot
    matches: tuple[TrafficRecord, ...]
    selected: tuple[TrafficRecord, ...]
    selected_by_id: dict[str, TrafficRecord]

    @property
    def is_available(self) -> bool:
        return self.snapshot.is_available


def _project(scope: Scope, snapshots: Mapping[str, FeedSnapshot], previous: Mapping[str, ScopeFeed]):
    result: dict[str, ScopeFeed] = {}
    for source, snapshot in snapshots.items():
        prior = previous.get(source)
        if prior is not None and prior.snapshot.records is snapshot.records:
            # A cache hit or an unsuccessful poll cannot change geographic membership.
            result[source] = (
                prior
                if prior.snapshot is snapshot
                else ScopeFeed(snapshot, prior.matches, prior.selected, prior.selected_by_id)
            )
            continue
        matches = scope.select(snapshot.records)
        selected = matches[: scope.record_limit]
        result[source] = ScopeFeed(snapshot, matches, selected, {r.identifier: r for r in selected})
    return result


def _has_changed(old: TrafficRecord, new: TrafficRecord) -> bool:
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


class TrafficCoordinator(DataUpdateCoordinator[dict[str, ScopeFeed]]):
    """Poll on HA's clock while the gateway decides which statewide feeds are due."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        lease: GatewayLease,
        scope: Scope,
        sources: tuple[str, ...],
    ) -> None:
        super().__init__(
            hass, _LOGGER, config_entry=entry, name=entry.title, update_interval=timedelta(minutes=1)
        )
        self.scope = scope
        self.sources = sources
        self.lease = lease
        self._force = False
        self.needs_initial_refresh = False
        self._seen: dict[str, dict[str, TrafficRecord]] = {}
        self._last_diff: dict[str, FeedSnapshot] = {}

    def get_feed(self, source: str) -> ScopeFeed | None:
        return self.data.get(source) if self.data else None

    def get_last_success(self, source: str) -> datetime | None:
        feed = self.get_feed(source)
        return feed.snapshot.last_success if feed else None

    async def async_force_refresh(self) -> None:
        """Coalesce repeated button presses through HA's refresh debouncer."""
        self._force = True
        await self.async_request_refresh()

    async def _async_update_data(self) -> dict[str, ScopeFeed]:
        force, self._force = self._force, False
        try:
            # With ten selected feeds the statewide quota spans almost a minute.
            # Load the entry as soon as one feed works, then finish the initial sweep
            # in a task owned by the entry. Validation often already has fresh alerts.
            if not self.data and len(self.sources) > 1:
                first = "alerts" if "alerts" in self.sources else self.sources[0]
                initial = await self.lease.gateway.async_refresh((first,))
                if initial[first].is_available:
                    waiting = FeedSnapshot(error="Waiting for the first UDOT update")
                    snapshots = {key: initial.get(key, waiting) for key in self.sources}
                    self.needs_initial_refresh = True
                else:
                    snapshots = await self.lease.gateway.async_refresh(self.sources)
            else:
                snapshots = await self.lease.gateway.async_refresh(self.sources, force=force)
        except AuthError:
            raise ConfigEntryAuthFailed(translation_domain=DOMAIN, translation_key="invalid_auth") from None

        if not self.data and not any(s.is_available for s in snapshots.values()):
            # HA will retry the initial setup. One healthy feed is enough for partial service.
            raise UpdateFailed(translation_domain=DOMAIN, translation_key="no_sources")
        if self.data and all(self.data[k].snapshot is v for k, v in snapshots.items()):
            return self.data
        return await self.hass.async_add_executor_job(_project, self.scope, snapshots, self.data or {})

    @callback
    def async_publish_report_changes(self) -> None:
        """Keep a healthy baseline through outages. Never announce first-load records."""
        if not self.last_update_success or self.config_entry is None:
            return
        remaining = REPORT_EVENT_LIMIT
        omitted = 0
        for source in _EVENT_SOURCES:
            feed = self.get_feed(source)
            if not feed or not feed.is_available or self._last_diff.get(source) is feed.snapshot:
                continue
            self._last_diff[source] = feed.snapshot
            previous = self._seen.get(source)
            matches = {record.identifier: record for record in feed.matches}
            if previous is None:
                self._seen[source] = matches
                continue

            # A report can move outside the radius. A removal requires it to disappear
            # from a complete statewide snapshot, not just from the scoped selection.
            statewide = {r.identifier for r in feed.snapshot.records}
            changes = [
                (key, "added" if key not in previous else "updated")
                for key, r in matches.items()
                if key not in previous or _has_changed(previous[key], r)
            ]
            changes.extend((key, "removed") for key in previous if key not in statewide)
            self._seen[source] = {**{k: r for k, r in previous.items() if k in statewide}, **matches}
            for key, kind in changes[:remaining]:
                self.hass.bus.async_fire(
                    REPORT_CHANGED,
                    {
                        "config_entry_id": self.config_entry.entry_id,
                        "source": source,
                        "record_id": key,
                        "change": kind,
                    },
                )
            published = min(remaining, len(changes))
            remaining -= published
            omitted += len(changes) - published
        if omitted:
            self.hass.bus.async_fire(
                REPORT_OVERFLOW,
                {
                    "config_entry_id": self.config_entry.entry_id,
                    "skipped": omitted,
                },
            )
