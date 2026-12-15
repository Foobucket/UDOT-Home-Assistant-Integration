# Copyright 2026 - Foobucket

"""Serve dated published work windows through Home Assistant's calendar platform."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from datetime import UTC, datetime
from hashlib import blake2s
from typing import TYPE_CHECKING

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entities import FeedEntity
from .names import record_label
from .records import TrafficRecord
from .reports import ReportWindow, get_public_value, get_report_windows

if TYPE_CHECKING:
    from . import UdotConfigEntry

PARALLEL_UPDATES = 0
_CALENDARS = {"events": "published_windows", "alerts": "alert_windows"}


async def async_setup_entry(
    _hass: HomeAssistant, entry: UdotConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add calendars to enabled feeds with published schedules."""
    async_add_entities(
        _PublishedWindows(entry, source, _CALENDARS[source])
        for source in entry.runtime_data.sources
        if source in _CALENDARS
    )


def _calendar_event(report: TrafficRecord, window: ReportWindow) -> CalendarEvent:
    """Use the provider report's readable label and preserve window details."""
    detail = window.description or report.attributes.get("description") or report.attributes.get("message")
    # Keep private URL parameters and changing advisory text out of event IDs.
    restriction = blake2s(window.description.encode(), digest_size=8).hexdigest()
    return CalendarEvent(
        start=window.start,
        end=window.end,
        summary=record_label(report),
        description=get_public_value(detail) if isinstance(detail, str) else None,
        location=get_public_value(report.roadway),
        uid=f"{report.identifier}:{window.start.isoformat()}:{window.end.isoformat()}:{restriction}",
    )


class _PublishedWindows(FeedEntity, CalendarEntity):
    """Represent published schedules without treating them as real-time closure status."""

    def __init__(self, entry: UdotConfigEntry, source: str, identity: str) -> None:
        """Attach to the source device using its stable calendar identity."""
        super().__init__(entry, source, identity)
        self._reports: Sequence[TrafficRecord] | None = None
        self._windows: tuple[tuple[TrafficRecord, ReportWindow], ...] = ()
        self._boundaries: tuple[datetime, ...] = ()

    def _current_windows(self) -> tuple[tuple[TrafficRecord, ReportWindow], ...]:
        """Index windows and boundaries once per updated set of matching reports."""
        if not self.available or (feed := self.feed) is None:
            return ()
        if feed.matches is not self._reports:
            self._reports = feed.matches
            self._windows = tuple(
                sorted(
                    ((report, window) for report in feed.matches for window in get_report_windows(report)),
                    key=lambda pair: (pair[1].start, pair[1].end, pair[0].title, pair[0].identifier),
                )
            )
            self._boundaries = tuple(
                sorted({date for _, window in self._windows for date in (window.start, window.end)})
            )
        return self._windows

    @property
    def event(self) -> CalendarEvent | None:
        """Return the earliest upcoming or ongoing published window."""
        now = datetime.now(UTC)
        active = next((pair for pair in self._current_windows() if pair[1].end > now), None)
        return _calendar_event(*active) if active is not None else None

    def _next_transition(self, now: datetime) -> datetime | None:
        """Update the calendar state as a scheduled window starts or ends."""
        if not self._current_windows():
            return None
        index = bisect_right(self._boundaries, now)
        return self._boundaries[index] if index < len(self._boundaries) else None

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Read uncapped calendar matches within the user's requested time range."""
        result = []
        for report, window in self._current_windows():
            if window.start >= end_date:
                break
            if window.end > start_date:
                result.append(_calendar_event(report, window))
        return result
