# Copyright 2026 - Foobucket
"""Configure named Utah traffic scopes and replace credentials in place."""

import json
import logging
from collections.abc import Mapping
from typing import Any, Literal

import probatio
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlowWithReload
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector
from homeassistant.helpers.translation import async_get_translations

from .definitions import DOMAIN, FEEDS
from .gateway import RATE_PAUSED, AuthError, FeedError
from .options import EXTRAS, PRESETS, validate_options
from .runtime import acquire_gateway
from .scope import MAX_CORRIDOR_TEXT, SCOPE_DISTANCES, Scope, ScopeInputError
from .studio import preview, zone_options
from .units import FOLLOW_HOME_ASSISTANT, UNIT_CHOICES, UNIT_SYSTEM, unit_preference, uses_metric

_UNITS = selector.SelectSelector(
    selector.SelectSelectorConfig(options=list(UNIT_CHOICES), translation_key=UNIT_SYSTEM)
)
_MODES = ("radius", "corridor", "statewide")
_TITLE = "UDOT Utah"
_DEFAULT_SOURCES = ("events", "alerts", "roadconditions", "cameras")
_DIRECTIONS = ("all", "northbound", "southbound", "eastbound", "westbound")
_LOGGER = logging.getLogger(__name__)
_KEY = probatio.Required(probatio.Secret("api_key"))
_PASSWORD = selector.TextSelector(selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD))
_MODE = selector.SelectSelector(selector.SelectSelectorConfig(options=list(_MODES), translation_key="mode"))


def _number(low: float, high: float, step: float | Literal["any"] = "any") -> selector.NumberSelector:
    """Render numeric bounds as an editable box."""
    return selector.NumberSelector(
        selector.NumberSelectorConfig(min=low, max=high, step=step, mode=selector.NumberSelectorMode.BOX)
    )


def _scope_schema(
    hass: HomeAssistant, mode: str, values: Mapping[str, Any], metric: bool, *, is_existing_mode: bool = False
) -> probatio.Schema:
    """Show only settings used by the chosen coverage. Use HA's native map picker."""
    fields: dict[Any, Any] = {}
    if mode in {"radius", "statewide"}:
        center = values.get("location") or {
            "latitude": values.get("latitude", hass.config.latitude),
            "longitude": values.get("longitude", hass.config.longitude),
        }
        fields[probatio.Required("location", default=center)] = selector.LocationSelector()
    elif mode == "corridor":
        corridor = values.get("corridor", "")
        if isinstance(corridor, Mapping):
            corridor = json.dumps(corridor, separators=(",", ":"))
        fields[probatio.Required("corridor", default=corridor)] = selector.TextSelector(
            selector.TextSelectorConfig(multiline=True)
        )
    if (distance := SCOPE_DISTANCES.get(mode)) is not None:
        key = distance.key(metric)
        default = distance.default_km if metric else distance.default_mi
        if is_existing_mode or key in values:
            try:
                default = distance.display(values, metric)
            except ValueError:
                pass  # Provide an editable default if the stored distance was invalid.
        fields[probatio.Required(key, default=default)] = _number(*distance.bounds(metric))
    if mode == "radius":
        fields[probatio.Optional("zone", description={"suggested_value": values.get("zone")})] = (
            selector.EntitySelector(selector.EntitySelectorConfig(domain="zone"))
        )
    fields.update(
        {
            probatio.Required(
                "enhanced_ui", default=values.get("enhanced_ui", True)
            ): selector.BooleanSelector(),
            probatio.Required(
                "trip_summaries", default=values.get("trip_summaries", not is_existing_mode)
            ): selector.BooleanSelector(),
            probatio.Required(
                "sources", default=values.get("sources", list(_DEFAULT_SOURCES))
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=list(FEEDS),
                    translation_key="source",
                    multiple=True,
                )
            ),
            # An omitted optional field means the user cleared the previous filter.
            probatio.Optional(
                "roads", description={"suggested_value": values.get("roads", "")}
            ): selector.TextSelector(),
            probatio.Optional(
                "direction", description={"suggested_value": _direction_option(values.get("direction"))}
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(options=list(_DIRECTIONS), translation_key="direction")
            ),
            probatio.Required(
                "is_unlocated_included", default=values.get("is_unlocated_included", True)
            ): selector.BooleanSelector(),
            probatio.Optional(
                "duration_minutes", description={"suggested_value": values.get("duration_minutes", 0)}
            ): _number(0, 720, 1),
            probatio.Required("record_limit", default=values.get("record_limit", 5)): _number(1, 200, 1),
        }
    )
    return probatio.Schema(fields)


def _direction_option(value: object) -> str:
    """Map previously stored compass abbreviations onto the selector choices."""
    text = "".join(ch for ch in str(value).casefold() if ch.isalpha())
    return next(
        (name for name in _DIRECTIONS[1:] if text in (name, name[:-5], name[0], name[0] + "b")), "all"
    )


def _settings(
    mode: str,
    submitted: Mapping[str, Any],
    units: str,
    metric: bool,
    previous: Mapping[str, Any] | None = None,
) -> tuple[dict[str, Any], str | None]:
    """Build plain config-entry JSON. Do not persist coordinates from unused modes."""
    values = dict(submitted)
    # Home Assistant number selectors can return a whole number as a float.
    if isinstance(duration := values.get("duration_minutes"), float) and duration.is_integer():
        values["duration_minutes"] = int(duration)
    values["mode"] = mode
    values[UNIT_SYSTEM] = units
    if mode in {"radius", "statewide"}:
        center = values.pop("location", {})
        if not isinstance(center, Mapping):
            return values, "invalid_scope"
        values.update(latitude=center.get("latitude"), longitude=center.get("longitude"))
    sources = values.get("sources")
    if (
        not isinstance(sources, (list, tuple))
        or not sources
        or any(not isinstance(k, str) or k not in FEEDS for k in sources)
    ):
        return values, "missing_feeds"
    values["sources"] = list(dict.fromkeys(sources))
    try:
        if (distance := SCOPE_DISTANCES.get(mode)) is not None:
            # Interpret the unit shown when the scope form was opened, even if HA changed meanwhile.
            amount = values.pop(distance.key(metric))
            original = previous if previous is not None and previous.get("mode", "radius") == mode else None
            key, value = distance.setting(amount, metric, original)
            values[key] = value
        scope = Scope.create(values)
    except ScopeInputError as err:
        return values, err.translation_key
    except TypeError, ValueError:
        return values, "invalid_scope"
    if mode == "corridor":
        # Store just the validated positions. Feature properties may contain
        # private notes and can dwarf the route itself.
        values["corridor"] = json.dumps(
            {"type": "MultiLineString", "coordinates": scope.corridor}, separators=(",", ":")
        )
        # The wrapper and normalized numbers can be longer than the submitted
        # line. Enforce the same limit that applies when this entry reloads.
        if len(values["corridor"]) > MAX_CORRIDOR_TEXT:
            return values, "corridor_too_large"
    if previous:
        for name in EXTRAS - {"zone"}:
            if name in previous:
                values.setdefault(name, previous[name])
    try:
        return validate_options(values), None
    except ValueError, TypeError:
        return values, "invalid_scope"


async def _check_key(hass: HomeAssistant, key: str) -> str | None:
    """Validate without writing the key, request URLs, or provider text to logs."""
    if (
        not key
        or len(key) > 256
        or not key.isascii()
        or not key.isprintable()
        or any(ch.isspace() for ch in key)
    ):
        return "invalid_auth"
    lease = acquire_gateway(hass, key)
    try:
        await lease.gateway.async_validate()
    except AuthError:
        return "invalid_auth"
    except FeedError as err:
        return "throttled" if str(err) == RATE_PAUSED else "cannot_connect"
    except Exception as err:
        _LOGGER.error("Unexpected UDOT credential check failure (%s)", type(err).__name__)
        return "unknown"
    finally:
        lease.release()
    return None


def _stored_key(data: Mapping[str, Any]) -> str:
    """Keep an entry with a missing credential repairable without grouping it with others."""
    key = data.get("api_key")
    return key.strip() if isinstance(key, str) else ""


class UdotConfigFlow(ConfigFlow, domain=DOMAIN):
    """A credential may serve multiple routes. An entry represents one named scope."""

    VERSION = 1

    def __init__(self) -> None:
        """Retain only the inputs needed to complete this flow."""
        self._key = ""
        self._preview = False
        self._pending: dict[str, Any] = {}
        self._title = _TITLE
        self._preset = "nearby"
        self._mode = "radius"
        self._units = FOLLOW_HOME_ASSISTANT
        self._metric = False
        self._old_key: str | None = None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Verify the key before collecting potentially lengthy route geometry."""
        error = None
        reusable = {
            entry.entry_id: entry
            for entry in self.hass.config_entries.async_entries(DOMAIN)
            if _stored_key(entry.data)
        }
        fields: dict[Any, Any] = {_KEY: _PASSWORD}
        if reusable:
            fields = {
                probatio.Optional(probatio.Secret("api_key")): _PASSWORD,
                probatio.Optional("reuse"): selector.SelectSelector(
                    selector.SelectSelectorConfig(
                        options=[
                            selector.SelectOptionDict(value=k, label=e.title) for k, e in reusable.items()
                        ]
                    )
                ),
            }
        if user_input is not None:
            self._title = user_input.get("title", "").strip() or _TITLE
            self._mode = user_input.get("mode", "radius")
            self._units = user_input.get(UNIT_SYSTEM, FOLLOW_HOME_ASSISTANT)
            self._preset = user_input.get("preset", "nearby")
            if self._preset == "statewide":
                self._mode = "statewide"
            self._preview = user_input.get("preview", False)
            key = user_input.get("api_key", "").strip()
            if reuse := user_input.get("reuse"):
                key = _stored_key(reusable[reuse].data) if not key and reuse in reusable else ""
            if (
                self._mode not in _MODES
                or self._units not in UNIT_CHOICES
                or not self._title.isprintable()
                or len(self._title) > 80
            ):
                error = "invalid_scope"
            elif not (error := await _check_key(self.hass, key)):
                self._key = key
                self._metric = uses_metric(self.hass, {UNIT_SYSTEM: self._units})
                return await self.async_step_scope()
        return self.async_show_form(
            step_id="user",
            description_placeholders={"registration_url": "https://www.udottraffic.utah.gov/developers/doc"},
            data_schema=probatio.Schema(
                {
                    **fields,
                    probatio.Required("preview", default=False): selector.BooleanSelector(),
                    probatio.Required("preset", default="nearby"): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=list(PRESETS), translation_key="preset")
                    ),
                    probatio.Required("title", default=self._title): selector.TextSelector(),
                    probatio.Required("mode", default=self._mode): _MODE,
                    probatio.Required(UNIT_SYSTEM, default=self._units): _UNITS,
                }
            ),
            errors={"base": error} if error else {},
        )

    async def async_step_scope(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Validate and store the selected feeds and coverage."""
        error = None
        if user_input is not None:
            options, error = await self.hass.async_add_executor_job(
                _settings, self._mode, user_input, self._units, self._metric
            )
            if not error:
                try:
                    options = zone_options(self.hass, options)
                except ValueError:
                    error = "invalid_scope"
                else:
                    if self._preview:
                        self._pending = options
                        return await self.async_step_preview()
                    return self.async_create_entry(
                        title=self._title, data={"api_key": self._key}, options=options
                    )
        return self.async_show_form(
            step_id="scope",
            data_schema=_scope_schema(
                self.hass, self._mode, user_input or {"sources": list(PRESETS[self._preset])}, self._metric
            ),
            errors={"base": error} if error else {},
        )

    async def async_step_preview(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Preview only locally cached rows. Never spend an extra provider request here."""
        if user_input is not None:
            return self.async_create_entry(
                title=self._title, data={"api_key": self._key}, options=self._pending
            )
        lease = acquire_gateway(self.hass, self._key)
        try:
            snapshots = lease.gateway.get_snapshots(self._pending["sources"])
            result = await self.hass.async_add_executor_job(preview, self._pending, snapshots)
        finally:
            lease.release()
        labels = await async_get_translations(self.hass, self.hass.config.language, "selector", [DOMAIN])
        rows = []
        for key, counts in result["feeds"].items():
            values = " / ".join(
                str(counts[f]) if counts[f] is not None else "…" for f in ("matching", "selected", "entities")
            )
            name = labels.get(f"component.{DOMAIN}.selector.source.options.{key}", FEEDS[key].name)
            rows.append(f"- **{name}** · {values}")
        return self.async_show_form(
            step_id="preview",
            data_schema=probatio.Schema({}),
            description_placeholders={"counts": "\n".join(rows)},
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Remember the rejected credential across a multi-step repair."""
        self._old_key = _stored_key(entry_data)
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Repair every scope sharing this rejected key in one operation."""
        return await self._replace_key(self._get_reauth_entry(), "reauth_confirm", user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Replace the key for a single scope unless the owner selects all."""
        return await self._replace_key(self._get_reconfigure_entry(), "reconfigure", user_input)

    async def _replace_key(
        self, entry: ConfigEntry, step: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Validate the replacement before changing entries or resolving repair flows."""
        error = None
        old_key = _stored_key(entry.data)
        if self._old_key is None:
            self._old_key = old_key
        if self._old_key != old_key:
            return self.async_abort(reason="credential_changed")

        def siblings() -> list[ConfigEntry]:
            """Find matching entries again after validation yields to another flow."""
            return [
                other
                for other in self.hass.config_entries.async_entries(DOMAIN)
                if old_key and other.entry_id != entry.entry_id and _stored_key(other.data) == old_key
            ]

        if user_input is not None:
            key = user_input["api_key"].strip()
            if not (error := await _check_key(self.hass, key)):
                if _stored_key(entry.data) != old_key:
                    return self.async_abort(reason="credential_changed")
                if step == "reauth_confirm" or user_input.get("update_shared"):
                    for other in siblings():
                        self.hass.config_entries.async_update_entry(
                            other, data={**other.data, "api_key": key}
                        )
                        for repair in list(other.async_get_active_flows(self.hass, {"reauth"})):
                            self.hass.config_entries.flow.async_abort(repair["flow_id"])
                        if other.disabled_by is None:
                            self.hass.config_entries.async_schedule_reload(other.entry_id)
                return self.async_update_reload_and_abort(entry, data_updates={"api_key": key})
        fields: dict[object, selector.TextSelector | selector.BooleanSelector] = {_KEY: _PASSWORD}
        if step == "reconfigure" and siblings():
            fields[probatio.Optional("update_shared", default=False)] = selector.BooleanSelector()
        return self.async_show_form(
            step_id=step,
            description_placeholders={"scope": entry.title, "count": str(len(siblings()) + 1)},
            data_schema=probatio.Schema(fields),
            errors={"base": error} if error else {},
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlowWithReload:
        """Keep a scope's configuration and its entity identities together."""
        return ScopeOptionsFlow()


class ScopeOptionsFlow(OptionsFlowWithReload):
    """Change coverage without replacing devices, schedules or automation targets."""

    _mode = "radius"
    _units = FOLLOW_HOME_ASSISTANT
    _metric = False
    _revision = ""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose which coverage-specific settings to show."""
        if not self._revision:
            self._revision = self.config_entry.modified_at.isoformat()
        self._mode = self.config_entry.options.get("mode", "radius")
        self._units = unit_preference(self.config_entry.options)
        if user_input and user_input.get("mode") in _MODES:
            self._mode = user_input["mode"]
            self._units = user_input.get(UNIT_SYSTEM, self._units)
            self._metric = uses_metric(self.hass, {UNIT_SYSTEM: self._units})
            return await self.async_step_scope()
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(
                {
                    probatio.Required("mode", default=self._mode): _MODE,
                    probatio.Required(UNIT_SYSTEM, default=self._units): _UNITS,
                }
            ),
        )

    async def async_step_scope(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Replace options so cleared filters and unused geometry are discarded."""
        if self._revision != self.config_entry.modified_at.isoformat():
            return self.async_abort(reason="stale_revision")
        previous = self.config_entry.options
        error = None
        if user_input is not None:
            options, error = await self.hass.async_add_executor_job(
                _settings, self._mode, user_input, self._units, self._metric, previous
            )
            if not error:
                try:
                    options = zone_options(self.hass, options)
                except ValueError:
                    error = "invalid_scope"
                else:
                    if self._revision != self.config_entry.modified_at.isoformat():
                        return self.async_abort(reason="stale_revision")
                    return self.async_create_entry(title="", data=options)
        return self.async_show_form(
            step_id="scope",
            data_schema=_scope_schema(
                self.hass,
                self._mode,
                user_input or previous,
                self._metric,
                is_existing_mode=self._mode == previous.get("mode", "radius"),
            ),
            errors={"base": error} if error else {},
        )
