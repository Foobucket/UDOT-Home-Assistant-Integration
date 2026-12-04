# Copyright 2026 - Foobucket

"""Serve dated published work windows through Home Assistant's calendar platform."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entities import STATE_TEXT_LIMIT, FeedEntity
from .records import TrafficRecord
from .reports import get_report_windows

if TYPE_CHECKING:
    from . import UdotConfigEntry


async def async_setup_entry(
    _hass: HomeAssistant, entry: UdotConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Add a calendar to scopes subscribed to the Events feed."""
    if "events" in entry.runtime_data.sources:
        async_add_entities([_PublishedWork(entry)])


def _calendar_events(
    reports: Sequence[TrafficRecord], start: datetime, end: datetime | None = None
) -> list[CalendarEvent]:
    """Translate complete dated windows that overlap the requested calendar range."""
    events = []
    for report in reports:
        for window in get_report_windows(report):
            if window.end <= start or end is not None and window.start >= end:
                continue
            events.append(
                CalendarEvent(
                    start=window.start,
                    end=window.end,
                    summary=window.title[:STATE_TEXT_LIMIT],
                    location=report.roadway,
                    uid=f"{report.identifier}:{window.start.isoformat()}:{window.end.isoformat()}:{window.title}",
                )
            )
    events.sort(key=lambda event: (event.start, event.end, event.summary))
    return events


class _PublishedWork(FeedEntity, CalendarEntity):
    """Represent published schedules without treating them as real-time closure status."""

    def __init__(self, entry: UdotConfigEntry) -> None:
        """Attach to the Events device using the existing calendar identity."""
        super().__init__(entry, "events", "published_windows", "Roadwork and restrictions")

    @property
    def event(self) -> CalendarEvent | None:
        """Return the earliest upcoming or ongoing published window."""
        if not self.available or (feed := self.feed) is None:
            return None
        return next(iter(_calendar_events(feed.matches, datetime.now(UTC))), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """Read uncapped calendar matches within the user's requested time range."""
        if not self.available or (feed := self.feed) is None:
            return []
        return await hass.async_add_executor_job(_calendar_events, feed.matches, start_date, end_date)
