# Copyright 2026 - Foobucket
"""Resolve a scope's unit selection against Home Assistant's current settings."""

from collections.abc import Mapping
from typing import TYPE_CHECKING

from homeassistant.const import UnitOfLength
from homeassistant.util.unit_system import UnitSystem

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

UNIT_SYSTEM = "unit_system"
FOLLOW_HOME_ASSISTANT = "home_assistant"
IMPERIAL = "imperial"
METRIC = "metric"
UNIT_CHOICES = (FOLLOW_HOME_ASSISTANT, IMPERIAL, METRIC)


def unit_preference(options: Mapping[str, object]) -> str:
    """Keep existing scopes on their original US units until an owner changes them."""
    choice = options.get(UNIT_SYSTEM)
    return choice if isinstance(choice, str) and choice in UNIT_CHOICES else IMPERIAL


def uses_metric(hass: HomeAssistant, options: Mapping[str, object]) -> bool:
    """Follow the local length unit when requested, falling back to US units."""
    choice = unit_preference(options)
    if choice == FOLLOW_HOME_ASSISTANT:
        system = getattr(hass.config, "units", None)
        return isinstance(system, UnitSystem) and system.length_unit == UnitOfLength.KILOMETERS
    return choice == METRIC
