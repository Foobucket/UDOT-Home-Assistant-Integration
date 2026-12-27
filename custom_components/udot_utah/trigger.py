# Copyright 2026 - Foobucket
"""Expose the bounded traffic change stream in the automation editor."""

from typing import Any, cast, override

import probatio
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.trigger import (
    Trigger,
    TriggerActionRunner,
    TriggerConfig,
    TriggerNotTriggeredReporter,
)
from homeassistant.helpers.typing import ConfigType

from .changes import TRAFFIC_CHANGE

_SCHEMA = probatio.Schema({probatio.Required("options"): {probatio.Required("config_entry_id"): str}})


class _TrafficTrigger(Trigger):
    """Listen only to future transitions in the selected trip. No initial replay."""

    kinds: frozenset[str]

    @classmethod
    @override
    async def async_validate_config(cls, hass: HomeAssistant, config: ConfigType) -> ConfigType:
        """Accept a saved trip even when its feeds are temporarily offline."""
        return cast(ConfigType, _SCHEMA(config))

    def __init__(self, hass: HomeAssistant, config: TriggerConfig) -> None:
        super().__init__(hass, config)
        assert config.options is not None
        self._entry_id: str = config.options["config_entry_id"]

    @override
    async def async_attach_runner(
        self, run_action: TriggerActionRunner, did_not_trigger: TriggerNotTriggeredReporter | None = None
    ) -> CALLBACK_TYPE:
        """Subscribe to the same transitions as the record change blueprint."""

        @callback
        def receive(event: Event[dict[str, Any]]) -> None:
            data = event.data
            if data.get("config_entry_id") == self._entry_id and data.get("kind") in self.kinds:
                # Keep the fields fixed even for a manually fired bus event.
                run_action(
                    {
                        field: data.get(field)
                        for field in (
                            "config_entry_id",
                            "kind",
                            "source",
                            "record_id",
                            "after_gap",
                            "current_flag",
                            "phase",
                        )
                    },
                    "UDOT Utah traffic changed",
                )

        return self._hass.bus.async_listen(TRAFFIC_CHANGE, receive)


class _Closure(_TrafficTrigger):
    """An event appeared as a full closure or changed to a full closure."""

    kinds = frozenset({"closure_reported", "closure_escalated"})


class _Interval(_TrafficTrigger):
    """An existing report crossed its posted start."""

    kinds = frozenset({"window_started"})


class _Outage(_TrafficTrigger):
    """A previously complete enabled source stopped providing a complete feed."""

    kinds = frozenset({"feed_failed"})


async def async_get_triggers(hass: HomeAssistant) -> dict[str, type[Trigger]]:
    """Return the native editor options shared by all configured trips."""
    return {
        "full_closure_reported": _Closure,
        "published_window_started": _Interval,
        "feed_coverage_lost": _Outage,
    }
