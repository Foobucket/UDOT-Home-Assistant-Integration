# Copyright 2026 - Foobucket

"""Publish scoped source diagnostics, report text, and documented measurements."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from math import isfinite
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import PERCENTAGE, Platform, UnitOfSpeed, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entities import STATE_TEXT_LIMIT, FeedEntity, SelectedRecordEntity, async_discover_entities
from .records import TrafficRecord
from .reports import get_public_value, get_report_phase

if TYPE_CHECKING:
    from . import UdotConfigEntry

_REPORT_FIELDS = {
    "alerts": ("message",),
    "events": ("description", "event_type"),
    "roadconditions": ("road_condition", "weather_condition"),
    "weatherstations": ("surface_status", "precipitation"),
    "messagesigns": ("message_text", "messages"),
    "snowplows": ("bearing",),
    "forecast": ("forecast_info",),
    "mountainpasses": ("surface_status", "forecasts"),
    "restareas": ("location",),
}


@dataclass(frozen=True, slots=True)
class _Measurement:
    """Name, units, and Home Assistant semantics for one provider measurement."""

    field: str
    name: str
    device_class: SensorDeviceClass | None = None
    unit: str | None = None


_STATION_MEASUREMENTS = (
    _Measurement(
        "air_temperature", "Air temperature", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.FAHRENHEIT
    ),
    _Measurement(
        "surface_temp", "Road temperature", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.FAHRENHEIT
    ),
    _Measurement("relative_humidity", "Humidity", SensorDeviceClass.HUMIDITY, PERCENTAGE),
    _Measurement("wind_speed_avg", "Wind speed", SensorDeviceClass.WIND_SPEED, UnitOfSpeed.MILES_PER_HOUR),
    _Measurement("wind_speed_gust", "Wind gust", SensorDeviceClass.WIND_SPEED, UnitOfSpeed.MILES_PER_HOUR),
)
_PARKING_CAPACITY = (
    _Measurement("car_stalls", "Car parking capacity"),
    _Measurement("truck_stalls", "Truck parking capacity"),
)
_AS_REPORTED = {
    "weatherstations": {
        "dewpoint_temp": "Dew point as reported",
        "sub_surface_temp": "Subsurface temperature as reported",
        "wind_direction": "Wind direction",
    },
    "mountainpasses": {
        "air_temperature": "Air temperature as reported",
        "surface_temp": "Road temperature as reported",
        "visibility": "Visibility as reported",
        "wind_speed": "Wind speed as reported",
        "wind_gust": "Wind gust as reported",
        "wind_direction": "Wind direction",
        "max_elevation": "Elevation as reported",
    },
}


async def async_setup_entry(
    _hass: HomeAssistant, entry: UdotConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up per-feed summaries and discover sensors for selected reports."""
    async_add_entities(
        entity
        for source in entry.runtime_data.sources
        for entity in (_MatchingRecords(entry, source), _LastSuccessfulFetch(entry, source))
    )

    def create_sensors(record: TrafficRecord) -> Iterator[SensorEntity]:
        """Select relevant report and measurement sensors for a source record."""
        if record.source in _REPORT_FIELDS:
            yield _Report(entry, record)
        if record.source == "weatherstations":
            for measurement in _STATION_MEASUREMENTS:
                yield _MeasuredValue(entry, record, measurement)
        if record.source == "restareas":
            for measurement in _PARKING_CAPACITY:
                yield _MeasuredValue(entry, record, measurement)
        for field, name in _AS_REPORTED.get(record.source, {}).items():
            if _as_text(record.attributes.get(field)) is not None:
                yield _PublishedText(entry, record, field, name)

    async_discover_entities(
        entry, async_add_entities, create_sensors, transient_platform=(Platform.SENSOR, "report")
    )


class _MatchingRecords(FeedEntity, SensorEntity):
    """Count every match, including reports outside the individual entity limit."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry: UdotConfigEntry, source: str) -> None:
        """Keep the established source-summary identity."""
        super().__init__(entry, source, "matching", "Matching records")

    @property
    def native_value(self) -> int | None:
        """Distinguish a successfully matched empty feed from failed data."""
        return len(feed.matches) if self.available and (feed := self.feed) is not None else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose the detail selection count and dashboard discovery label."""
        return {
            "traffic_summary": "matching_records",
            "selected_records": len(feed.selected)
            if self.available and (feed := self.feed) is not None
            else None,
        }


class _LastSuccessfulFetch(FeedEntity, SensorEntity):
    """Show the last complete download time even when a newer request fails."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, entry: UdotConfigEntry, source: str) -> None:
        """Keep the feed's diagnostic timestamp on its existing device."""
        super().__init__(entry, source, "last_fetch", "Last successful fetch")

    @property
    def available(self) -> bool:
        """Allow access to the last timestamp through a source outage."""
        return True

    @property
    def native_value(self) -> datetime | None:
        """Return the latest known successful fetch, or unknown before one succeeds."""
        return self.coordinator.get_last_success(self._source_key)


class _Report(SelectedRecordEntity, SensorEntity):
    """Expose the selected report label with bounded structured attributes."""

    _unrecorded_attributes = frozenset({"report"})

    def __init__(self, entry: UdotConfigEntry, record: TrafficRecord) -> None:
        """Keep one text entity per provider record."""
        super().__init__(entry, record, "report", record.title[:STATE_TEXT_LIMIT])

    @property
    def native_value(self) -> str | None:
        """Choose readable provider text and preserve a blank sign message."""
        if (record := self.record) is None:
            return None
        for field in _REPORT_FIELDS[record.source]:
            value = record.attributes.get(field)
            if field in {"forecast_info", "forecasts"}:
                if forecast := _forecast_text(value):
                    return forecast
                continue
            if isinstance(value, tuple) and value:
                value = value[0]
            if text := _as_text(value):
                return text
        if record.source == "messagesigns":
            return "No message" if record.attributes.get("messages") == () else None
        return record.title[:STATE_TEXT_LIMIT]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose relevant provider details without large recorder attributes."""
        if (record := self.record) is None:
            return {}
        attributes = {
            "source": record.source,
            "record_id": record.identifier,
            "roadway": record.roadway,
            "direction": record.direction,
            "report": get_public_value(record.attributes),
        }
        if record.source == "events":
            attributes["published_window_phase"] = get_report_phase(record, datetime.now(UTC))
        return attributes


class _MeasuredValue(SelectedRecordEntity, SensorEntity):
    """Publish only finite numeric source readings, including an explicit zero."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry: UdotConfigEntry, record: TrafficRecord, measurement: _Measurement) -> None:
        """Associate the provider field with its published metadata and stable identity."""
        super().__init__(entry, record, measurement.field, f"{record.title} {measurement.name}")
        self._field = measurement.field
        self._attr_device_class = measurement.device_class
        self._attr_native_unit_of_measurement = measurement.unit

    @property
    def native_value(self) -> int | float | None:
        """Distinguish an absent reading from a reported numeric measurement."""
        if (record := self.record) is None:
            return None
        value = record.attributes.get(self._field)
        if type(value) is int or isinstance(value, float) and isfinite(value):
            return value
        return None


def _as_text(value: object) -> str | None:
    """Expose a supplied scalar as text without inferring a unit or numeric state."""
    if isinstance(value, str):
        return value.strip()[:STATE_TEXT_LIMIT] or None
    if type(value) is int or isinstance(value, float) and isfinite(value):
        return str(value)
    return None


def _forecast_text(value: object) -> str | None:
    """Read text or a condition from the first usable published forecast period."""
    for period in value if isinstance(value, tuple) else (value,):
        if isinstance(period, Mapping):
            for key in ("condition", "forecast", "description"):
                if text := _as_text(period.get(key)):
                    return text
        elif isinstance(period, str) and (text := _as_text(period)):
            return text
    return None


class _PublishedText(SelectedRecordEntity, SensorEntity):
    """Preserve source observations that lack a documented numeric unit."""

    def __init__(self, entry: UdotConfigEntry, record: TrafficRecord, field: str, name: str) -> None:
        """Assign a unique field identity independent of changes in the reading."""
        super().__init__(entry, record, field, f"{record.title} {name}")
        self._field = field

    @property
    def native_value(self) -> str | None:
        """Expose the reading without suggesting a standard measurement unit."""
        return _as_text(record.attributes.get(self._field)) if (record := self.record) is not None else None
