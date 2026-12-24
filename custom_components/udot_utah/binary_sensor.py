# Copyright 2026 - Foobucket

"""Expose feed availability and flags that UDOT explicitly reports."""

from __future__ import annotations

from collections.abc import Iterator
from functools import partial
from typing import TYPE_CHECKING, Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .changes import SIGNAL, reading
from .entities import EntitySpec, FeedEntity, SelectedRecordEntity, async_discover_entities
from .records import TrafficRecord
from .reports import get_aggregate_flag, get_source_flag

if TYPE_CHECKING:
    from . import UdotConfigEntry
    from .coordinator import ScopeFeed

_FLAGS = {"events": "is_full_closure", "alerts": "high_importance"}
PARALLEL_UPDATES = 0


async def async_setup_entry(
    _hass: HomeAssistant, entry: UdotConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Create health indicators and closure or importance flags for their feeds."""
    sources = entry.runtime_data.sources
    summaries: list[BinarySensorEntity] = [_SourceHealth(entry, source) for source in sources]
    summaries.extend(_ReportedFlag(entry, source, _FLAGS[source]) for source in sources if source in _FLAGS)
    if "events" in sources:
        summaries.append(_EventPresence(entry))
    if "weatherstations" in sources and entry.options.get("trip_summaries", False):
        summaries.append(_ColdSurface(entry))
    async_add_entities(summaries)

    def create_flags(record: TrafficRecord) -> Iterator[EntitySpec]:
        """Create the per-record full-closure indicator only for Events."""
        if record.source == "events":
            yield EntitySpec("closure", partial(_RecordClosure, entry, record))

    if "events" in sources:
        async_discover_entities(entry, create_flags)


class _ColdSurface(FeedEntity, BinarySensorEntity):
    """A surface-temperature threshold does not establish the presence of ice."""

    def __init__(self, entry: UdotConfigEntry) -> None:
        """Use an independent summary ID tied to the weather feed."""
        super().__init__(entry, "weatherstations", "pavement_freezing")
        self._entry = entry
        self._attr_capability_attributes = {
            "traffic_summary": "pavement_freezing",
            "source": "weatherstations",
        }

    async def async_added_to_hass(self) -> None:
        """Republish on an expiry even if the next fetch is still pending."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL + self._entry.entry_id, self.async_write_ha_state)
        )

    @property
    def is_on(self) -> bool | None:
        """A missing eligible sample leaves the threshold unknown."""
        return reading(self._entry, "pavement_freezing").get("value")


class _SourceHealth(FeedEntity, BinarySensorEntity):
    """Keep diagnostic health readable even while the source is unavailable."""

    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: UdotConfigEntry, source: str) -> None:
        """Use the established feed-health identity."""
        super().__init__(entry, source, "feed_health")

    @property
    def available(self) -> bool:
        """Allow automations to inspect health during refresh failures."""
        return True

    @property
    def is_on(self) -> bool:
        """Return true only for a usable source view."""
        return super().available

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Surface a sanitized reason and the corresponding source key."""
        feed = self.feed
        return {
            "traffic_summary": "feed_available",
            "source": self._source_key,
            "error": feed.snapshot.error if feed is not None else None,
        }

    def _has_view_changed(self, previous: ScopeFeed | None, current: ScopeFeed | None) -> bool:
        """Publish health and error changes even if the row selection is unchanged."""
        if previous is None or current is None:
            return previous is not current
        return (
            previous.is_available != current.is_available or previous.snapshot.error != current.snapshot.error
        )


class _ReportedFlag(FeedEntity, BinarySensorEntity):
    """Aggregate flags over the entire match set, including hidden detail records."""

    def __init__(self, entry: UdotConfigEntry, source: str, field: str) -> None:
        """Keep the source and flag identity independent of the configured filters."""
        super().__init__(entry, source, field)
        self._field = field
        # HA drops extra state attributes while unavailable. Keep the static
        # role in capabilities so a dashboard can still show an outage.
        self._attr_capability_attributes = {
            "traffic_summary": (
                "full_closure_reported" if self._source_key == "events" else "high_importance_alert_reported"
            ),
            "source": self._source_key,
        }

    @property
    def is_on(self) -> bool | None:
        """Preserve unknown flags unless another source record explicitly sets the flag."""
        if not self.available or (feed := self.feed) is None:
            return None
        return get_aggregate_flag(feed.matches, self._field)


class _EventPresence(FeedEntity, BinarySensorEntity):
    """Indicate whether the scope has a matching report in its healthy Events feed."""

    def __init__(self, entry: UdotConfigEntry) -> None:
        """Keep presence separate from the explicit full-closure flag."""
        super().__init__(entry, "events", "presence")

    @property
    def is_on(self) -> bool | None:
        """Report presence for the full match set, or unknown when unavailable."""
        return bool(feed.matches) if self.available and (feed := self.feed) is not None else None


class _RecordClosure(SelectedRecordEntity, BinarySensorEntity):
    """Expose one selected record's explicit all-lanes-closed field."""

    def __init__(self, entry: UdotConfigEntry, record: TrafficRecord) -> None:
        """Keep a separate registry identity from the text report."""
        super().__init__(entry, record, "closure", "event_closure")

    @property
    def is_on(self) -> bool | None:
        """Read the publisher's explicit flag without interpreting report prose."""
        return get_source_flag(record.attributes.get("is_full_closure")) if (record := self.record) else None
