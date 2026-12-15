# Copyright 2026 - Foobucket

"""Display selected report locations as native Home Assistant map markers."""

from __future__ import annotations

from collections.abc import Iterator
from functools import partial
from itertools import pairwise
from math import cos, hypot, radians
from typing import TYPE_CHECKING, Any

from homeassistant.components.geo_location import GeolocationEvent
from homeassistant.const import EVENT_CORE_CONFIG_UPDATE, Platform, UnitOfLength
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.location import distance
from homeassistant.util.unit_conversion import DistanceConverter

from .definitions import DOMAIN
from .entities import EntitySpec, SelectedRecordEntity, async_discover_entities
from .records import Coordinate, TrafficRecord

if TYPE_CHECKING:
    from . import UdotConfigEntry

PARALLEL_UPDATES = 0


def _marker_position(record: TrafficRecord) -> tuple[float, float] | None:
    """Prefer a reported position, otherwise place a point halfway along the longest line."""
    if record.latitude is not None and record.longitude is not None:
        return record.latitude, record.longitude
    if not record.geometry or record.source == "snowplows":
        return None
    best_line: tuple[Coordinate, ...] = ()
    best_lengths: tuple[float, ...] = ()
    best_total = -1.0
    for line in record.geometry:
        lengths = tuple(
            hypot(lat2 - lat1, ((lon2 - lon1 + 180) % 360 - 180) * cos(radians((lat1 + lat2) / 2)))
            for (lon1, lat1), (lon2, lat2) in pairwise(line)
        )
        if line and (total := sum(lengths)) > best_total:
            best_line, best_lengths, best_total = line, lengths, total
    remaining = best_total / 2
    for ((lon1, lat1), (lon2, lat2)), length in zip(pairwise(best_line), best_lengths, strict=True):
        if length and remaining <= length:
            ratio = remaining / length
            longitude = lon1 + ratio * ((lon2 - lon1 + 180) % 360 - 180)
            return lat1 + ratio * (lat2 - lat1), (longitude + 180) % 360 - 180
        remaining -= length
    return (best_line[0][1], best_line[0][0]) if best_line else None


async def async_setup_entry(
    hass: HomeAssistant, entry: UdotConfigEntry, _async_add_entities: AddEntitiesCallback
) -> None:
    """Discover a marker for each selected report with a usable location."""

    registry = er.async_get(hass)

    def create_markers(record: TrafficRecord) -> Iterator[EntitySpec]:
        """Require a position for new markers and retain an existing marker's identity."""
        has_position = (record.latitude is not None and record.longitude is not None) or (
            record.geometry and record.source != "snowplows"
        )
        if (
            has_position
            or registry.async_get_entity_id(
                Platform.GEO_LOCATION, DOMAIN, f"{entry.entry_id}:{record.source}:{record.identifier}:map"
            )
            is not None
        ):
            yield EntitySpec("map", partial(_TrafficMarker, entry, record))

    async_discover_entities(entry, create_markers)


class _TrafficMarker(SelectedRecordEntity, GeolocationEvent):
    """Track a currently selected position without tying entity identity to coordinates."""

    def __init__(self, entry: UdotConfigEntry, record: TrafficRecord) -> None:
        """Use the established marker identity and a bounded report label."""
        super().__init__(entry, record, "map", "location")
        self._attr_entity_registry_enabled_default = record.source == "events"
        self._position_record: TrafficRecord | None = None
        self._cached_position: tuple[float, float] | None = None

    async def async_added_to_hass(self) -> None:
        """Refresh distance when Home Assistant's home position or units change."""
        await super().async_added_to_hass()
        self.async_on_remove(self.hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, self._async_config_changed))

    @callback
    def _async_config_changed(self, _event: Event) -> None:
        """Publish distance from home in the scope's current unit."""
        self.async_write_ha_state()

    @property
    def source(self) -> str:
        """Expose the integration identifier selected by Home Assistant's map card."""
        return DOMAIN

    @property
    def _position(self) -> tuple[float, float] | None:
        """Resolve the current point from the selected provider record."""
        record = self.record
        if record is not self._position_record:
            self._position_record = record
            self._cached_position = _marker_position(record) if record is not None else None
        return self._cached_position

    @property
    def available(self) -> bool:
        """Hide markers whose reports are unavailable or lack a usable point."""
        return self._position is not None

    @property
    def latitude(self) -> float | None:
        """Return the marker latitude in decimal degrees."""
        return position[0] if (position := self._position) is not None else None

    @property
    def longitude(self) -> float | None:
        """Return the marker longitude in decimal degrees."""
        return position[1] if (position := self._position) is not None else None

    @property
    def unit_of_measurement(self) -> str:
        """Use the same distance unit for the number and its label."""
        return UnitOfLength.KILOMETERS if self.coordinator.uses_metric else UnitOfLength.MILES

    @property
    def distance(self) -> float | None:
        """Convert Home Assistant's geodesic distance from meters to the scope's units."""
        if (position := self._position) is None:
            return None
        result = distance(self.hass.config.latitude, self.hass.config.longitude, *position)
        return (
            DistanceConverter.convert(result, UnitOfLength.METERS, self.unit_of_measurement)
            if result is not None
            else None
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Describe the underlying feed while keeping the native map source label."""
        return {"feed_source": self._source_key, "record_id": self.record_id}
