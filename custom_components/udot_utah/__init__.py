# Copyright 2026 - Foobucket
"""Utah Department of Transportation traveler information for Home Assistant."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .actions import async_register_actions
from .coordinator import TrafficCoordinator
from .definitions import DOMAIN, FEEDS
from .runtime import acquire_gateway
from .scope import Scope

type UdotConfigEntry = ConfigEntry[TrafficCoordinator]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = (
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.CALENDAR,
    Platform.CAMERA,
    Platform.GEO_LOCATION,
    Platform.SENSOR,
)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Make read-only actions discoverable even when an entry is temporarily offline."""
    async_register_actions(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: UdotConfigEntry) -> bool:
    """Start a scope and let Home Assistant unwind its resources on failure or unload."""
    scope = await hass.async_add_executor_job(Scope.create, entry.options)
    sources = tuple(dict.fromkeys(entry.options.get("sources", FEEDS)))
    lease = acquire_gateway(hass, entry.data["api_key"])
    entry.async_on_unload(lease.release)
    coordinator = TrafficCoordinator(hass, entry, lease, scope, sources)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    coordinator.async_publish_report_changes()
    entry.async_on_unload(coordinator.async_add_listener(coordinator.async_publish_report_changes))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if coordinator.needs_initial_refresh:
        entry.async_create_background_task(
            hass, coordinator.async_refresh(), "UDOT initial feed update", eager_start=False
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: UdotConfigEntry) -> bool:
    """Unload platforms before releasing the entry's shared API client."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
