# Copyright 2026 - Foobucket

"""Publish scoped source diagnostics, report text, and documented measurements."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import (
    EVENT_CORE_CONFIG_UPDATE,
    EntityCategory,
    Platform,
    UnitOfLength,
    UnitOfSpeed,
    UnitOfTemperature,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback, async_get_current_platform

from .changes import SIGNAL, reading
from .definitions import DOMAIN
from .entities import (
    OPTIONAL_READINGS,
    STATE_TEXT_LIMIT,
    EntitySpec,
    FeedEntity,
    SelectedRecordEntity,
    async_discover_entities,
)
from .inventory import as_text, measurement_value
from .records import STATION_MEASUREMENT_UNITS, TrafficRecord
from .reports import (
    display_measurement,
    display_unit,
    get_public_value,
    get_report_phase,
    public_readings,
)
from .units import FOLLOW_HOME_ASSISTANT, unit_preference

if TYPE_CHECKING:
    from . import UdotConfigEntry
    from .coordinator import ScopeFeed

_REPORT_FIELDS = {
    "alerts": ("message",),
    "events": ("description", "event_type"),
    "roadconditions": ("road_condition", "weather_condition"),
    "weatherstations": ("surface_status", "precipitation"),
    "messagesigns": ("message_text",),
    "snowplows": ("bearing",),
    "forecast": ("forecast_info",),
    "mountainpasses": ("surface_status", "forecasts"),
    "restareas": ("location",),
}


@dataclass(frozen=True, slots=True)
class _Measurement:
    """The provider field doubles as the translation key for a reading."""

    field: str
    device_class: SensorDeviceClass | None = None


_STATION_MEASUREMENTS = (
    _Measurement("air_temperature", SensorDeviceClass.TEMPERATURE),
    _Measurement("surface_temp", SensorDeviceClass.TEMPERATURE),
    _Measurement("relative_humidity", SensorDeviceClass.HUMIDITY),
    _Measurement("wind_speed_avg", SensorDeviceClass.WIND_SPEED),
    _Measurement("wind_speed_gust", SensorDeviceClass.WIND_SPEED),
)
_PARKING_CAPACITY = (
    _Measurement("car_stalls"),
    _Measurement("truck_stalls"),
)
_MEASUREMENTS = {"weatherstations": _STATION_MEASUREMENTS, "restareas": _PARKING_CAPACITY}
_TRIP_SENSORS: dict[str, tuple[str, SensorDeviceClass | None, str | None]] = {
    "closures_in_window": ("events", None, None),
    "next_closure": ("events", SensorDeviceClass.TIMESTAMP, None),
    "highest_gust": ("weatherstations", SensorDeviceClass.WIND_SPEED, UnitOfSpeed.MILES_PER_HOUR),
    "lowest_surface": ("weatherstations", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.FAHRENHEIT),
    "highest_pass_gust": ("mountainpasses", SensorDeviceClass.WIND_SPEED, UnitOfSpeed.MILES_PER_HOUR),
    "lowest_visibility": ("mountainpasses", SensorDeviceClass.DISTANCE, UnitOfLength.MILES),
    "recent_plows": ("snowplows", None, None),
    "nearest_plow": ("snowplows", SensorDeviceClass.DISTANCE, UnitOfLength.MILES),
}
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: UdotConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up per-feed summaries and discover sensors for selected reports."""
    async_add_entities(
        entity
        for source in entry.runtime_data.sources
        for entity in (_MatchingRecords(entry, source), _LastSuccessfulFetch(entry, source))
    )
    async_add_entities(
        _TripReading(entry, key, source, kind, unit)
        for key, (source, kind, unit) in _TRIP_SENSORS.items()
        if source in entry.runtime_data.sources and entry.options.get("trip_summaries", False)
    )

    registry = er.async_get(hass)
    metric = entry.runtime_data.uses_metric
    _async_update_station_unit_defaults(entry, registry, metric)
    if unit_preference(entry.options) == FOLLOW_HOME_ASSISTANT and not {
        "weatherstations",
        "mountainpasses",
        "events",
        "snowplows",
    }.isdisjoint(entry.runtime_data.sources):
        platform = async_get_current_platform()

        @callback
        def update_units(_event: Event) -> None:
            """Update loaded unit-bearing sensors from cache when HA switches systems."""
            nonlocal metric
            if metric == (current := entry.runtime_data.uses_metric):
                return
            metric = current
            _async_update_station_unit_defaults(entry, registry, metric)
            # Registry updates republish numeric station sensors. Report attributes
            # and optional text readings must also be rewritten in the new units.
            for entity in platform.entities.values():
                if (
                    isinstance(entity, (_Report, _PublishedText))
                    and entity.coordinator is entry.runtime_data
                    and (record := entity.record) is not None
                    and (
                        record.measurement_units
                        or (record.source == "events" and record.attributes.get("restrictions"))
                    )
                ):
                    entity.async_write_ha_state()

        entry.async_on_unload(hass.bus.async_listen(EVENT_CORE_CONFIG_UPDATE, update_units))

    def is_registered(record: TrafficRecord, field: str) -> bool:
        """Keep a previously discovered reading when the source no longer supplies it."""
        return (
            registry.async_get_entity_id(
                Platform.SENSOR, DOMAIN, f"{entry.entry_id}:{record.source}:{record.identifier}:{field}"
            )
            is not None
        )

    def create_sensors(record: TrafficRecord) -> Iterator[EntitySpec]:
        """Select relevant report and measurement sensors for a source record."""
        if record.source in _REPORT_FIELDS:
            yield EntitySpec("report", partial(_Report, entry, record))
        for measurement in _MEASUREMENTS.get(record.source, ()):
            field = measurement.field
            if measurement_value(record, field) is not None or is_registered(record, field):
                yield EntitySpec(field, partial(_MeasuredValue, entry, record, measurement))
        for field in OPTIONAL_READINGS.get(record.source, ()):
            if as_text(record.attributes.get(field)) is not None or is_registered(record, field):
                yield EntitySpec(field, partial(_PublishedText, entry, record, field))

    async_discover_entities(entry, create_sensors)


def _async_update_station_unit_defaults(
    entry: UdotConfigEntry, registry: er.EntityRegistry, metric: bool
) -> None:
    """Keep the scope's station defaults in sync while preserving per-entity overrides."""
    default_options = f"{Platform.SENSOR}.private"
    unit_key = "suggested_unit_of_measurement"
    for item in er.async_entries_for_config_entry(registry, entry.entry_id):
        if item.domain != Platform.SENSOR or item.platform != DOMAIN:
            continue
        tail = item.unique_id.removeprefix(f"{entry.entry_id}:")
        field = tail.rsplit(":", 1)[-1]
        if (spec := _TRIP_SENSORS.get(field)) and tail == f"{spec[0]}:{field}":
            unit = spec[2]
        elif tail.startswith("weatherstations:"):
            unit = STATION_MEASUREMENT_UNITS.get(field)
        else:
            continue
        if unit is None:
            continue
        unit = display_unit(unit, metric=metric)
        current: Mapping[str, Any] = item.options.get(default_options, {})
        if current.get(unit_key) != unit:
            # HA stores its initial suggestion separately from any explicit per-entity unit.
            registry.async_update_entity_options(item.entity_id, default_options, {**current, unit_key: unit})


class _TripReading(FeedEntity, SensorEntity):
    """Publish shared worker results, keeping native units stable for Recorder."""

    # Keep freshness metadata live without storing every provider heartbeat.
    _unrecorded_attributes = frozenset({"updated_at", "oldest_update"})

    def __init__(
        self, entry: UdotConfigEntry, key: str, source: str, kind: SensorDeviceClass | None, unit: str | None
    ) -> None:
        """Keep entity creation opt-in on existing installations."""
        super().__init__(entry, source, key)
        self._entry = entry
        self._key = key
        self._attr_device_class = kind
        self._attr_native_unit_of_measurement = unit
        self._attr_capability_attributes = {"traffic_summary": key, "source": source}
        if kind != SensorDeviceClass.TIMESTAMP:
            self._attr_state_class = SensorStateClass.MEASUREMENT

    async def async_added_to_hass(self) -> None:
        """Listen for transitions at source age and schedule boundaries."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL + self._entry.entry_id, self.async_write_ha_state)
        )

    @property
    def suggested_unit_of_measurement(self) -> str | None:
        """Suggest the current scope preference without overriding a manual choice."""
        unit = self.native_unit_of_measurement
        return display_unit(unit, metric=self.coordinator.uses_metric) if unit else None

    @property
    def native_value(self) -> float | datetime | None:
        """Never present absent readings as measurements."""
        return reading(self._entry, self._key).get("value")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose age and coverage without duplicating the sensor's converted value."""
        return {
            k: v for k, v in reading(self._entry, self._key).items() if k not in {"unit", "value", "source"}
        }


class _MatchingRecords(FeedEntity, SensorEntity):
    """Count every match, including reports outside the individual entity limit."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry: UdotConfigEntry, source: str) -> None:
        """Keep the established source-summary identity."""
        super().__init__(entry, source, "matching", f"matching_{source}")

    @property
    def native_value(self) -> int | None:
        """Distinguish a successfully matched empty feed from failed data."""
        return len(feed.matches) if self.available and (feed := self.feed) is not None else None

    @property
    def capability_attributes(self) -> dict[str, Any]:
        """Keep the dashboard's feed row identifiable during an outage."""
        return {
            **(super().capability_attributes or {}),
            "traffic_summary": "matching_records",
            "source": self._source_key,
        }

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Only a complete result can supply a selection count."""
        return {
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
        super().__init__(entry, source, "last_fetch")

    @property
    def capability_attributes(self) -> dict[str, Any]:
        """Let a household dashboard identify the timestamp by source, even after a rename."""
        return {
            **(super().capability_attributes or {}),
            "traffic_summary": "last_fetch",
            "source": self._source_key,
        }

    @property
    def available(self) -> bool:
        """Allow access to the last timestamp through a source outage."""
        return True

    @property
    def native_value(self) -> datetime | None:
        """Return the latest known successful fetch, or unknown before one succeeds."""
        return self.coordinator.get_last_success(self._source_key)

    def _has_view_changed(self, previous: ScopeFeed | None, current: ScopeFeed | None) -> bool:
        """Skip polling notifications that do not change the last complete download time."""
        old = previous.snapshot.last_success if previous is not None else None
        new = current.snapshot.last_success if current is not None else None
        return old != new


class _Report(SelectedRecordEntity, SensorEntity):
    """Expose the selected report label with bounded structured attributes."""

    _unrecorded_attributes = frozenset({"report"})
    _is_incomplete_display_allowed = True

    def __init__(self, entry: UdotConfigEntry, record: TrafficRecord) -> None:
        """Keep one text entity per provider record."""
        super().__init__(entry, record, "report", f"report_{record.source}")

    @property
    def native_value(self) -> str | None:
        """Choose readable provider text and preserve a blank sign message."""
        if (record := self.record) is None:
            return None
        if record.source == "messagesigns":
            messages = record.attributes.get("message_text")
            if isinstance(messages, tuple):
                lines = filter(None, map(as_text, messages))
                return " / ".join(lines)[:STATE_TEXT_LIMIT] or "No message"
            return as_text(messages)
        for field in _REPORT_FIELDS[record.source]:
            value = record.attributes.get(field)
            if field in {"forecast_info", "forecasts"}:
                if forecast := _forecast_text(value):
                    return forecast
                continue
            if isinstance(value, tuple) and value:
                value = value[0]
            if text := as_text(value):
                return text
        # A vehicle name is not a bearing. An absent heading is unknown.
        return None if record.source == "snowplows" else get_public_value(record.title)[:STATE_TEXT_LIMIT]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Expose relevant provider details without large recorder attributes."""
        if (record := self.record) is None:
            return {}
        readings, units = public_readings(record, metric=self.coordinator.uses_metric)
        attributes = {
            "source": record.source,
            "record_id": record.identifier,
            "roadway": get_public_value(record.roadway),
            "direction": get_public_value(record.direction),
            "report_title": get_public_value(record.title)[:STATE_TEXT_LIMIT],
            "data_status": "complete" if self.feed and self.feed.is_available else "incomplete",
            "report": readings,
        }
        if units:
            attributes["measurement_units"] = units
        if record.source in {"events", "alerts"}:
            feed = self.feed
            assert feed is not None
            attributes["published_window_phase"] = get_report_phase(
                record, datetime.now(UTC), windows=feed.schedule(record)
            )
        return attributes

    def _next_transition(self, now: datetime) -> datetime | None:
        """Refresh the public schedule phase when its next boundary passes."""
        if (record := self.record) is None or record.source not in {"events", "alerts"}:
            return None
        feed = self.feed
        assert feed is not None
        return min(
            (date for window in feed.schedule(record) for date in (window.start, window.end) if date > now),
            default=None,
        )


class _MeasuredValue(SelectedRecordEntity, SensorEntity):
    """Publish only finite numeric source readings, including an explicit zero."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, entry: UdotConfigEntry, record: TrafficRecord, measurement: _Measurement) -> None:
        """Associate the provider field with its published metadata and stable identity."""
        super().__init__(entry, record, measurement.field, measurement.field)
        self._field = measurement.field
        self._attr_device_class = measurement.device_class
        self._attr_native_unit_of_measurement = STATION_MEASUREMENT_UNITS.get(measurement.field)

    @property
    def suggested_unit_of_measurement(self) -> str | None:
        """Let HA convert its stable native readings and honor an explicit user override."""
        if (unit := self.native_unit_of_measurement) is None:
            return None
        return display_unit(unit, metric=self.coordinator.uses_metric)

    @property
    def native_value(self) -> int | float | None:
        """Distinguish an absent reading from a reported numeric measurement."""
        return measurement_value(record, self._field) if (record := self.record) is not None else None


def _forecast_text(value: object) -> str | None:
    """Read text or a condition from the first usable published forecast period."""
    for period in value if isinstance(value, tuple) else (value,):
        if isinstance(period, Mapping):
            for key in ("condition_reason", "condition", "forecast", "description"):
                if text := as_text(period.get(key)):
                    timeframe = as_text(period.get("timeframe")) if key == "condition_reason" else None
                    return f"{timeframe}: {text}"[:STATE_TEXT_LIMIT] if timeframe else text
        elif isinstance(period, str) and (text := as_text(period)):
            return text
    return None


class _PublishedText(SelectedRecordEntity, SensorEntity):
    """Keep optional observations in a text sensor with a unit when known."""

    _attr_entity_registry_enabled_default = False

    def __init__(self, entry: UdotConfigEntry, record: TrafficRecord, field: str) -> None:
        """Assign a unique field identity independent of changes in the reading."""
        super().__init__(entry, record, field, field)
        self._field = field

    @property
    def native_value(self) -> str | None:
        """Display optional readings in the scope’s units when UDOT identifies the measurement."""
        if (record := self.record) is None:
            return None
        value = record.attributes.get(self._field)
        if (unit := record.measurement_units.get(self._field)) and isinstance(value, int | float):
            reading, unit = display_measurement(value, unit, metric=self.coordinator.uses_metric)
            return f"{reading:g} {unit}" if reading is not None else None
        return as_text(value)
