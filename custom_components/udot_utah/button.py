# Copyright 2026 - Foobucket

"""Let a user request a refresh through the normal shared request budget."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entities import scope_device

if TYPE_CHECKING:
    from . import UdotConfigEntry

PARALLEL_UPDATES = 0


async def async_setup_entry(
    _hass: HomeAssistant, entry: UdotConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Register one refresh button per entry regardless of current feed health."""
    async_add_entities([_RefreshFeeds(entry)])


class _RefreshFeeds(ButtonEntity):
    """Request another fetch for the sources enabled in this scope."""

    _attr_icon = "mdi:refresh"
    _attr_has_entity_name = True
    _attr_translation_key = "refresh"

    def __init__(self, entry: UdotConfigEntry) -> None:
        """Keep the existing button identity across reloads and key replacement."""
        self._coordinator = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}:refresh"
        self._attr_device_info = scope_device(entry)

    async def async_press(self) -> None:
        """Refresh eligible feeds through the shared rate limiter."""
        await self._coordinator.async_force_refresh()
