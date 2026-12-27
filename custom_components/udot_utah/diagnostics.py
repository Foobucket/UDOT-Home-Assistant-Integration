# Copyright 2026 - Foobucket
"""Export configuration and health counts without publishing keys, routes or locations."""

from collections import Counter
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_integration

from .definitions import DOMAIN, FEEDS
from .scope import SCOPE_DISTANCES
from .units import IMPERIAL, METRIC, UNIT_SYSTEM, unit_preference, uses_metric

if TYPE_CHECKING:
    from . import UdotConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: UdotConfigEntry) -> dict[str, Any]:
    """Use an allowlist so future provider or configuration fields stay private."""
    integration = await async_get_integration(hass, DOMAIN)
    options = entry.options
    raw_sources = options.get("sources", tuple(FEEDS))
    enabled = [key for key in FEEDS if isinstance(raw_sources, (tuple, list)) and key in raw_sources]
    metric = uses_metric(hass, options)
    configured: dict[str, Any] = {
        "sources": enabled,
        UNIT_SYSTEM: unit_preference(options),
        "effective_unit_system": METRIC if metric else IMPERIAL,
    }
    mode = options.get("mode", "radius")
    if mode in ("radius", "corridor", "statewide"):
        configured["mode"] = mode
        if (distance := SCOPE_DISTANCES.get(mode)) is not None:
            try:
                configured[distance.key(metric)] = distance.display(options, metric)
            except ValueError:
                pass  # Leave invalid distance values out of the public settings.
    if type(options.get("record_limit")) in (int, float):
        configured["record_limit"] = options["record_limit"]
    roads = options.get("roads", "")
    configured["road_filter_count"] = (
        sum(bool(name.strip()) for name in roads.split(",")) if isinstance(roads, str) else None
    )
    entities = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    result: dict[str, Any] = {
        "integration_version": integration.version,
        "entry_version": entry.version,
        "entry_state": entry.state.value,
        "settings": configured,
        "entity_counts": dict(Counter(entity.domain for entity in entities)),
        "is_scope_available": False,
        "sources": {},
    }
    if (
        entry.state is not ConfigEntryState.LOADED
        or (coordinator := getattr(entry, "runtime_data", None)) is None
    ):
        return result
    result["gateway"] = coordinator.lease.gateway.diagnostics(coordinator.sources)
    result["request_health"] = coordinator.lease.gateway.health(coordinator.sources)
    result["selection"] = {
        "feed_overrides": len(coordinator.scope.rules),
        "pinned_records": sum(len(rule.pins) for rule in coordinator.scope.rules.values()),
        "zone_linked": bool(options.get("zone")),
        "enhanced_ui": bool(options.get("enhanced_ui", True)),
    }
    for key, feed in (coordinator.data or {}).items():
        snapshot = feed.snapshot
        healthy = coordinator.last_update_success and feed.is_available
        result["is_scope_available"] |= healthy
        result["sources"][key] = {
            "is_available": healthy,
            "interval_s": FEEDS[key].interval,
            "matching_count": len(feed.matches) if healthy else None,
            "selected_count": len(feed.selected) if healthy else None,
            "outside_entity_limit": len(feed.matches) - len(feed.selected) if healthy else None,
            "rows_received": snapshot.row_count,
            "rows_rejected": snapshot.rejected_rows,
            "conflicting_aliases": sum(row.alias_conflicts for row in snapshot.records),
            "last_success": snapshot.last_success.isoformat() if snapshot.last_success else None,
            "last_received": snapshot.last_received.isoformat() if snapshot.last_received else None,
            "error": snapshot.error,
        }
    return result
