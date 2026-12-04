# Copyright 2026 - Foobucket

"""Display selected report locations as native Home Assistant map markers."""

from __future__ import annotations

from collections.abc import Iterator
from typing import TYPE_CHECKING, Any

from homeassistant.components.geo_location import GeolocationEvent
from homeassistant.const import Platform, UnitOfLength
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.location import distance

from .definitions import DOMAIN
from .entities import STATE_TEXT_LIMIT, SelectedRecordEntity, async_discover_entities
from .records import TrafficRecord

if TYPE_CHECKING:
    from . import UdotConfigEntry

_METERS_PER_KILOMETER = 1000


def _marker_position(record: TrafficRecord) -> tuple[float, float] | None:
    """Read a reported point, or a representative vertex when the feed supplies linework only."""
    if record.latitude is not None and record.longitude is not None:
        return record.latitude, record.longitude
    if record.geometry and record.source != "snowplows":
        line = max(record.geometry, key=len)
        longitude, latitude = line[len(line) // 2]
        return latitude, longitude
    return None


async def async_setup_entry(
    _hass: HomeAssistant, entry: UdotConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Discover a marker for each selected report with a usable location."""

    def create_markers(record: TrafficRecord) -> Iterator[GeolocationEvent]:
        """Skip records that cannot be placed on a map."""
        if _marker_position(record) is not None:
            yield _TrafficMarker(entry, record)

    async_discover_entities(
        entry, async_add_entities, create_markers, transient_platform=(Platform.GEO_LOCATION, "map")
    )


class _TrafficMarker(SelectedRecordEntity, GeolocationEvent):
    """Track a currently selected position without tying entity identity to coordinates."""

    _attr_unit_of_measurement = UnitOfLength.KILOMETERS

    def __init__(self, entry: UdotConfigEntry, record: TrafficRecord) -> None:
        """Use the established marker identity and a bounded report label."""
        super().__init__(entry, record, "map", record.title[:STATE_TEXT_LIMIT])

    @property
    def source(self) -> str:
        """Expose the integration identifier selected by Home Assistant's map card."""
        return DOMAIN

    @property
    def _position(self) -> tuple[float, float] | None:
        """Resolve the current point from the selected provider record."""
        return _marker_position(record) if (record := self.record) is not None else None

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
    def distance(self) -> float | None:
        """Report distance in kilometers from Home Assistant's configured home."""
        if (position := self._position) is None:
            return None
        result = distance(self.hass.config.latitude, self.hass.config.longitude, *position)
        return result / _METERS_PER_KILOMETER if result is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Describe the underlying feed while keeping the native map source label."""
        return {"feed_source": self._source_key, "record_id": self.record_id}
