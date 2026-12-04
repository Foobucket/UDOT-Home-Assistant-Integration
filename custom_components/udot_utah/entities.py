# Copyright 2026 - Foobucket

"""Keep Home Assistant entity IDs stable when source records and scope options change."""

from __future__ import annotations

from asyncio import Task
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from homeassistant.core import callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import ScopeFeed, TrafficCoordinator
from .definitions import DOMAIN, FEEDS
from .records import TrafficRecord

if TYPE_CHECKING:
    from . import UdotConfigEntry

STATE_TEXT_LIMIT = 250
SOURCE_ATTRIBUTION = "Data provided by the Utah Department of Transportation"
_TRANSIENT_SOURCES = frozenset({"events", "alerts"})


class FeedEntity(CoordinatorEntity[TrafficCoordinator]):
    """Represent a feed within one independently configured Home Assistant entry."""

    _attr_has_entity_name = True
    _attr_attribution = SOURCE_ATTRIBUTION

    def __init__(self, entry: UdotConfigEntry, source: str, identity: str, name: str) -> None:
        """Associate the entity with a source device and an identity independent of its label."""
        super().__init__(entry.runtime_data, context=source)
        self._source_key = source
        self._attr_unique_id = f"{entry.entry_id}:{source}:{identity}"
        self._attr_name = name
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{entry.entry_id}:{source}")},
            name=f"{entry.title} {FEEDS[source].name}",
            manufacturer="Utah Department of Transportation",
        )

    @property
    def feed(self) -> ScopeFeed | None:
        """Read the current published view for this entity's source."""
        return self.coordinator.get_feed(self._source_key)

    @property
    def available(self) -> bool:
        """Require both a successful coordinator update and a usable source snapshot."""
        return super().available and (feed := self.feed) is not None and feed.is_available


class SelectedRecordEntity(FeedEntity):
    """Represent a provider record when it is in the scope's current detail selection."""

    def __init__(self, entry: UdotConfigEntry, record: TrafficRecord, identity: str, name: str) -> None:
        """Use the provider's identifier for the entity while allowing the label to change."""
        super().__init__(entry, record.source, f"{record.identifier}:{identity}", name)
        self.record_id = record.identifier

    @property
    def record(self) -> TrafficRecord | None:
        """Resolve the record by ID without using older data from a failed refresh."""
        if not super().available or (feed := self.feed) is None:
            return None
        return feed.selected_by_id.get(self.record_id)

    @property
    def available(self) -> bool:
        """Expose a missing or unselected record as unavailable."""
        return self.record is not None


@callback
def async_discover_entities(
    entry: UdotConfigEntry,
    async_add_entities: AddEntitiesCallback,
    create_entities: Callable[[TrafficRecord], Iterable[Entity]],
    *,
    transient_platform: tuple[str, str] | None = None,
) -> None:
    """Discover records on first setup and as a feed's detail selection changes."""
    coordinator = entry.runtime_data
    active: dict[str, tuple[str, Entity]] = {}
    previous_records: dict[tuple[str, str], tuple[TrafficRecord, set[str]]] = {}
    last_checked = {}
    update_task: Task[None] | None = None
    is_update_pending = False

    async def reconcile_selection() -> None:
        """Retire obsolete runtime entities and add the currently selected detail entities."""
        nonlocal is_update_pending
        while is_update_pending:
            is_update_pending = False
            if coordinator.last_update_success:
                await update_platform()

    async def update_platform() -> None:
        """Apply one successful set of feed snapshots to the platform."""
        published = coordinator.data
        feeds = {source: feed for source, feed in (published or {}).items() if feed.is_available}
        current_records = {}
        pending: dict[str, tuple[str, Entity]] = {}
        selected_ids = set()
        for source, feed in feeds.items():
            for record in feed.selected:
                key = (source, record.identifier)
                previous = previous_records.get(key)
                if previous is not None and previous[0] is record and previous[1] <= active.keys():
                    identities = previous[1]
                else:
                    identities = set()
                    for entity in create_entities(record):
                        if (identity := entity.unique_id) is None:
                            continue
                        identities.add(identity)
                        if identity not in active:
                            pending[identity] = (source, entity)
                selected_ids.update(identities)
                current_records[key] = (record, identities)
        for identity, (source, entity) in tuple(active.items()):
            if source in feeds and identity not in selected_ids:
                active.pop(identity)
                if entity.hass is not None and entity.entity_id is not None:
                    await entity.async_remove()

        if coordinator.data is not published or not coordinator.last_update_success:
            return

        if transient_platform is not None:
            platform, suffix = transient_platform
            for source in feeds.keys() & _TRANSIENT_SOURCES:
                snapshot = feeds[source].snapshot
                if last_checked.get(source) is not snapshot:
                    _async_prune_reports(entry, coordinator, source, platform, suffix, snapshot.records)
                    last_checked[source] = snapshot

        previous_records.clear()
        previous_records.update(current_records)
        if pending:
            active.update(pending)
            async_add_entities([entity for _, entity in pending.values()])

    @callback
    def schedule_reconciliation() -> None:
        """Keep at most one reconciliation job active for the loaded platform."""
        nonlocal update_task, is_update_pending
        is_update_pending = True
        if update_task is None or update_task.done():
            update_task = entry.async_create_background_task(
                coordinator.hass, reconcile_selection(), f"{DOMAIN} update record entities"
            )

    schedule_reconciliation()
    entry.async_on_unload(coordinator.async_add_listener(schedule_reconciliation))


@callback
def _async_prune_reports(
    entry: UdotConfigEntry,
    coordinator: TrafficCoordinator,
    source: str,
    platform: str,
    suffix: str,
    records: Iterable[TrafficRecord],
) -> None:
    """Remove autogenerated registry entries for reports absent from a healthy full feed."""
    retained = {record.identifier for record in records}
    prefix = f"{entry.entry_id}:{source}:"
    postfix = f":{suffix}"
    registry = er.async_get(coordinator.hass)
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        if item.domain != platform or item.platform != DOMAIN:
            continue
        if not item.unique_id.startswith(prefix) or not item.unique_id.endswith(postfix):
            continue
        report_id = item.unique_id[len(prefix) : -len(postfix)]
        if report_id not in retained and _is_autogenerated(registry, item):
            registry.async_remove(item.entity_id)
            coordinator.hass.states.async_remove(item.entity_id)


def _is_autogenerated(registry: er.EntityRegistry, item: er.RegistryEntry) -> bool:
    """Preserve user-configured entries and ambiguous names as registry identities."""
    if (
        item.name
        or item.icon
        or item.area_id
        or item.labels
        # A freshly generated HA entity already has an alias for its computed name.
        or item.aliases != [er.COMPUTED_NAME]
        or item.compat_aliases
        or item.categories
        or item.disabled_by
        or item.hidden_by
        or item.options
    ):
        return False
    # Home Assistant's own preview includes device and area naming rules.
    return registry.async_regenerate_entity_id(item) == item.entity_id
