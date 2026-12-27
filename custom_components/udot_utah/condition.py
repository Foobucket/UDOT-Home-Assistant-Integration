# Copyright 2026 - Foobucket
"""Home Assistant conditions for published closure intervals."""

from datetime import UTC, datetime, timedelta
from typing import Unpack, cast, override

import probatio
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers.condition import Condition, ConditionCheckParams, ConditionConfig
from homeassistant.helpers.typing import ConfigType

from .actions import _minutes
from .coordinator import TrafficCoordinator
from .definitions import DOMAIN
from .records import read_flag

_SCHEMA = probatio.Schema(
    {
        probatio.Required("options"): {
            probatio.Required("config_entry_id"): str,
            probatio.Optional("duration_minutes", default=0): _minutes,
            probatio.Optional("leave_in", default=0): _minutes,
        }
    }
)


class _Overlap(Condition):
    """Match only positive overlap evidence from a loaded trip's complete event feed."""

    @classmethod
    @override
    async def async_validate_config(cls, hass: HomeAssistant, config: ConfigType) -> ConfigType:
        """Validate even when the entry has not loaded yet."""
        return cast(ConfigType, _SCHEMA(config))

    def __init__(self, hass: HomeAssistant, config: ConditionConfig) -> None:
        super().__init__(hass, config)
        assert config.options is not None
        self._entry_id: str = config.options["config_entry_id"]
        self._delay = timedelta(minutes=config.options["leave_in"])
        self._duration = timedelta(minutes=config.options["duration_minutes"])

    @override
    def _async_check(self, **kwargs: Unpack[ConditionCheckParams]) -> bool:
        """Use the precomputed interval index. No I/O, future weather or location lookup."""
        entry = self._hass.config_entries.async_get_entry(self._entry_id)
        if not entry or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
            return False
        coordinator: TrafficCoordinator = entry.runtime_data
        feed = coordinator.get_feed("events")
        if not coordinator.last_update_success or not feed or not feed.is_available:
            return False
        start = datetime.now(UTC) + self._delay
        end = start + self._duration
        for record, window in feed.windows:
            if window.start > start and window.start >= end:
                break
            if window.end > start and read_flag(record.attributes.get("is_full_closure")) is True:
                return True
        return False


async def async_get_conditions(hass: HomeAssistant) -> dict[str, type[Condition]]:
    """Expose a positive condition. Its inverse is never proof of an open road."""
    return {"closure_overlaps_drive": _Overlap}
