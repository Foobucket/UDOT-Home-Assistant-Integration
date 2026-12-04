# Copyright 2026 - Foobucket
"""Export aggregate health without exposing keys, report content, or travel locations."""

from homeassistant.core import HomeAssistant

from . import UdotConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: UdotConfigEntry) -> dict:
    coordinator = entry.runtime_data
    sources = {}
    for key, feed in (coordinator.data or {}).items():
        healthy = coordinator.last_update_success and feed.is_available
        sources[key] = {
            "is_available": healthy,
            "matching_count": len(feed.matches) if healthy else None,
            "selected_count": len(feed.selected) if healthy else None,
            "last_success": last.isoformat() if (last := feed.snapshot.last_success) else None,
            "error": feed.snapshot.error,
        }
    return {"is_scope_available": coordinator.last_update_success, "sources": sources}
