# Copyright 2026 - Foobucket
"""Utah Department of Transportation traveler information for Home Assistant."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryError, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.typing import ConfigType

from .actions import async_register_actions
from .changes import async_setup_changes
from .coordinator import TrafficCoordinator
from .definitions import DOMAIN, FEEDS
from .entities import (
    async_cleanup_disabled_sources,
    async_pause_entity_discovery,
    async_resume_entity_discovery,
    can_remove_source_device,
    scope_device,
)
from .notifications import async_forget_scope, async_setup_notifications, async_watch_scope
from .runtime import acquire_gateway
from .scope import Scope
from .studio import async_setup_studio, async_show_studio, zone_options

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
    await async_setup_notifications(hass)
    await async_setup_studio(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: UdotConfigEntry) -> bool:
    """Start a scope and let Home Assistant unwind its resources on failure or unload."""
    options = dict(entry.options)
    issue = f"missing_zone_{entry.entry_id}"
    if zone := options.get("zone"):
        try:
            options = zone_options(hass, options)
        except ValueError:
            ir.async_create_issue(
                hass,
                DOMAIN,
                issue,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="missing_zone",
            )
            raise ConfigEntryNotReady(translation_domain=DOMAIN, translation_key="invalid_scope") from None

        @callback
        def zone_changed(event: Event[EventStateChangedData]) -> None:
            """Occupancy changes alone do not alter the monitored geography."""
            try:
                current = zone_options(hass, options)
            except ValueError:
                current = {}
            if current != options:
                hass.config_entries.async_schedule_reload(entry.entry_id)

        entry.async_on_unload(async_track_state_change_event(hass, [zone], zone_changed))
    ir.async_delete_issue(hass, DOMAIN, issue)
    if options.get("mode") == "statewide" and "latitude" not in options and "longitude" not in options:
        # Before 1.1, statewide entries had no ranking center. HA's home
        # location is available locally and does not change the coverage area.
        options.update(latitude=hass.config.latitude, longitude=hass.config.longitude)
    try:
        scope = await hass.async_add_executor_job(Scope.create, options)
        enabled = options.get("sources", list(FEEDS))
        if (
            not isinstance(enabled, (tuple, list))
            or not enabled
            or any(not isinstance(key, str) or key not in FEEDS for key in enabled)
        ):
            raise ValueError("invalid enabled feed list")
        sources = tuple(dict.fromkeys(enabled))
    except TypeError, ValueError:
        raise ConfigEntryError(translation_domain=DOMAIN, translation_key="invalid_scope") from None
    key = entry.data.get("api_key")
    if not isinstance(key, str) or not key.strip():
        raise ConfigEntryAuthFailed(translation_domain=DOMAIN, translation_key="invalid_auth")
    lease = acquire_gateway(hass, key)
    entry.async_on_unload(lease.release)
    coordinator = TrafficCoordinator(hass, entry, lease, scope, sources)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    dr.async_get(hass).async_get_or_create_from_info(
        config_entry_id=entry.entry_id, device_info=scope_device(entry)
    )
    async_cleanup_disabled_sources(hass, entry, sources)
    coordinator.async_publish_report_changes()
    entry.async_on_unload(coordinator.async_add_listener(coordinator.async_publish_report_changes))
    await async_show_studio(hass, entry)
    async_setup_changes(hass, entry)
    async_watch_scope(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    if coordinator.needs_initial_refresh:
        entry.async_create_background_task(
            hass, coordinator.async_refresh(), "UDOT initial feed update", eager_start=False
        )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: UdotConfigEntry) -> bool:
    """Unload platforms before releasing the entry's shared API client."""
    coordinator = entry.runtime_data
    coordinator.unloading = True
    await async_pause_entity_discovery(hass, entry.entry_id)
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return True
    coordinator.unloading = False
    async_resume_entity_discovery(hass, entry.entry_id)
    return False


async def async_remove_entry(hass: HomeAssistant, entry: UdotConfigEntry) -> None:
    """Remove saved subscriptions only on permanent deletion."""
    ir.async_delete_issue(hass, DOMAIN, f"missing_zone_{entry.entry_id}")
    ir.async_delete_issue(hass, DOMAIN, f"missing_camera_views_{entry.entry_id}")
    await async_forget_scope(hass, entry.entry_id)


async def async_remove_config_entry_device(
    hass: HomeAssistant, entry: UdotConfigEntry, device_entry: dr.DeviceEntry
) -> bool:
    """Allow manual removal of a retired feed device belonging to the scope."""
    return can_remove_source_device(hass, entry, device_entry)
