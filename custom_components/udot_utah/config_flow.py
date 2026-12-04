# Copyright 2026 - Foobucket
"""Configure named Utah traffic scopes and replace credentials in place."""

from collections.abc import Mapping
from typing import Any

import probatio
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .definitions import DOMAIN, FEEDS
from .gateway import AuthError, FeedError
from .runtime import acquire_gateway
from .scope import Scope

_MODES = ("radius", "corridor", "statewide")
_TITLE = "UDOT Utah"
_KEY = probatio.Required(probatio.Secret("api_key"))
_PASSWORD = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))
_MODE = selector.SelectSelector(selector.SelectSelectorConfig(options=list(_MODES), translation_key="mode"))


def _number(low: float, high: float, step: float | str = "any") -> selector.NumberSelector:
    return selector.NumberSelector(selector.NumberSelectorConfig(min=low, max=high, step=step, mode="box"))


def _scope_schema(hass: HomeAssistant, mode: str, values: Mapping[str, Any]) -> probatio.Schema:
    """Show only settings used by the chosen coverage. Use HA's native map picker."""
    fields: dict[Any, Any] = {}
    if mode == "radius":
        center = values.get("location") or {
            "latitude": values.get("latitude", hass.config.latitude),
            "longitude": values.get("longitude", hass.config.longitude),
        }
        fields[probatio.Required("location", default=center)] = selector.LocationSelector()
        fields[probatio.Required("radius_km", default=values.get("radius_km", 50))] = _number(0.1, 1000)
    elif mode == "corridor":
        fields[probatio.Required("corridor", default=values.get("corridor", ""))] = selector.TextSelector(
            selector.TextSelectorConfig(multiline=True)
        )
        fields[probatio.Required("buffer_km", default=values.get("buffer_km", 2))] = _number(0.1, 100)
    fields.update(
        {
            probatio.Required("sources", default=values.get("sources", list(FEEDS))): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[selector.SelectOptionDict(value=k, label=f.name) for k, f in FEEDS.items()],
                    multiple=True,
                )
            ),
            probatio.Optional("roads", default=values.get("roads", "")): selector.TextSelector(),
            probatio.Optional("direction", default=values.get("direction", "")): selector.TextSelector(),
            probatio.Required(
                "is_unlocated_included", default=values.get("is_unlocated_included", True)
            ): selector.BooleanSelector(),
            probatio.Required("record_limit", default=values.get("record_limit", 25)): _number(1, 200, 1),
        }
    )
    return probatio.Schema(fields)


def _settings(mode: str, submitted: Mapping[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Build plain config-entry JSON. Do not persist coordinates from unused modes."""
    values = dict(submitted)
    values["mode"] = mode
    if mode == "radius":
        center = values.pop("location", {})
        if not isinstance(center, Mapping):
            return values, "invalid_scope"
        values.update(latitude=center.get("latitude"), longitude=center.get("longitude"))
    sources = values.get("sources")
    if not isinstance(sources, (list, tuple)) or not sources or any(k not in FEEDS for k in sources):
        return values, "missing_feeds"
    values["sources"] = list(dict.fromkeys(sources))
    try:
        Scope.create(values)
    except TypeError, ValueError:
        return values, "invalid_scope"
    return values, None


async def _check_key(hass: HomeAssistant, key: str) -> str | None:
    if not key or len(key) > 256 or not key.isascii() or any(ch.isspace() for ch in key):
        return "invalid_auth"
    lease = acquire_gateway(hass, key)
    try:
        await lease.gateway.async_validate()
    except AuthError:
        return "invalid_auth"
    except FeedError:
        return "cannot_connect"
    finally:
        lease.release()
    return None


class UdotConfigFlow(ConfigFlow, domain=DOMAIN):
    """A credential may serve multiple routes. An entry represents one named scope."""

    VERSION = 1

    def __init__(self) -> None:
        self._key = ""
        self._title = _TITLE
        self._mode = "radius"

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        error = None
        if user_input:
            self._title = user_input.get("title", "").strip() or _TITLE
            self._mode = user_input.get("mode", "radius")
            key = user_input["api_key"].strip()
            if self._mode not in _MODES:
                error = "invalid_scope"
            elif not (error := await _check_key(self.hass, key)):
                self._key = key
                return await self.async_step_scope()
        return self.async_show_form(
            step_id="user",
            description_placeholders={"registration_url": "https://www.udottraffic.utah.gov/developers/doc"},
            data_schema=probatio.Schema(
                {
                    _KEY: _PASSWORD,
                    probatio.Required("title", default=self._title): selector.TextSelector(),
                    probatio.Required("mode", default=self._mode): _MODE,
                }
            ),
            errors={"base": error} if error else {},
        )

    async def async_step_scope(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        error = None
        if user_input is not None:
            options, error = await self.hass.async_add_executor_job(_settings, self._mode, user_input)
            if not error:
                return self.async_create_entry(
                    title=self._title, data={"api_key": self._key}, options=options
                )
        return self.async_show_form(
            step_id="scope",
            data_schema=_scope_schema(self.hass, self._mode, user_input or {}),
            errors={"base": error} if error else {},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._replace_key(self._get_reauth_entry(), "reauth_confirm", user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._replace_key(self._get_reconfigure_entry(), "reconfigure", user_input)

    async def _replace_key(
        self, entry: ConfigEntry, step: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        error = None
        if user_input:
            key = user_input["api_key"].strip()
            if not (error := await _check_key(self.hass, key)):
                return self.async_update_reload_and_abort(entry, data_updates={"api_key": key})
        return self.async_show_form(
            step_id=step,
            data_schema=probatio.Schema({_KEY: _PASSWORD}),
            errors={"base": error} if error else {},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowWithReload:
        return ScopeOptionsFlow()


class ScopeOptionsFlow(OptionsFlowWithReload):
    """Change coverage without replacing devices, schedules or automation targets."""

    _mode = "radius"

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        self._mode = self.config_entry.options.get("mode", "radius")
        if user_input and user_input.get("mode") in _MODES:
            self._mode = user_input["mode"]
            return await self.async_step_scope()
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(
                {
                    probatio.Required("mode", default=self._mode): _MODE,
                }
            ),
        )

    async def async_step_scope(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        error = None
        if user_input is not None:
            options, error = await self.hass.async_add_executor_job(_settings, self._mode, user_input)
            if not error:
                return self.async_create_entry(title="", data=options)
        return self.async_show_form(
            step_id="scope",
            data_schema=_scope_schema(self.hass, self._mode, user_input or self.config_entry.options),
            errors={"base": error} if error else {},
        )
