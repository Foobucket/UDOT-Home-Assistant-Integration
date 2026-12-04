# Copyright 2026 - Foobucket

"""Let a user request a refresh through the normal shared request budget."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

if TYPE_CHECKING:
    from . import UdotConfigEntry


async def async_setup_entry(
    _hass: HomeAssistant, entry: UdotConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Register one refresh button per entry regardless of current feed health."""
    async_add_entities([_RefreshFeeds(entry)])


class _RefreshFeeds(ButtonEntity):
    """Request another fetch for the sources enabled in this scope."""

    _attr_icon = "mdi:refresh"

    def __init__(self, entry: UdotConfigEntry) -> None:
        """Keep the existing button identity across reloads and key replacement."""
        self._coordinator = entry.runtime_data
        self._attr_unique_id = f"{entry.entry_id}:refresh"
        self._attr_name = f"{entry.title} Refresh traffic feeds"

    async def async_press(self) -> None:
        """Refresh eligible feeds through the shared rate limiter."""
        await self._coordinator.async_force_refresh()
