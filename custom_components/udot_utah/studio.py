# Copyright 2026 - Foobucket
"""Serve local assets and expose revision-checked route editing to administrators."""

from __future__ import annotations

import asyncio
from collections import Counter
from pathlib import Path
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, cast

import probatio
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import SOURCE_USER, ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.typing import VolDictType
from homeassistant.util.hass_dict import HassKey

from .definitions import DOMAIN, FEEDS
from .gateway import FeedSnapshot
from .inventory import entity_count, view_problems, view_source
from .names import record_label
from .notifications.engine import trip_link
from .options import ALLOWED, export_settings, import_settings, validate_options
from .records import MAX_RECORDS, TrafficRecord
from .reports import get_public_value
from .scope import Scope
from .units import uses_metric

if TYPE_CHECKING:
    from . import UdotConfigEntry

type Data = dict[str, Any]
_ASSETS = "/udot_utah/2.2.0"
_PANEL = "udot-utah"
_USERS = HassKey[set[str]]("udot_utah.frontend_users")
_WORKERS = HassKey[asyncio.Semaphore]("udot_utah.editor_capacity")
_BASE: VolDictType = {probatio.Required("entry_id"): str}
_DRAFT: VolDictType = {**_BASE, probatio.Required("revision"): str, probatio.Required("options"): dict}
_COMMANDS: dict[str, VolDictType] = {
    "scopes": {},
    "preview": _DRAFT,
    "apply": _DRAFT,
    "health": _BASE,
    "catalog": {
        **_BASE,
        probatio.Required("source"): str,
        probatio.Optional("search"): str,
        probatio.Optional("offset"): probatio.All(int, probatio.Range(min=0, max=MAX_RECORDS)),
        probatio.Optional("options"): dict,
        probatio.Optional("revision"): str,
    },
    "export": {**_BASE, probatio.Required("private"): bool},
    "import": {**_BASE, probatio.Required("preset"): dict},
    "duplicate": {**_BASE, probatio.Required("title"): str},
}


def zone_options(hass: HomeAssistant, values: Data) -> Data:
    """Resolve a live zone without falling back to saved or statewide coordinates."""
    if not (zone := values.get("zone")):
        return values
    if (
        not isinstance(zone, str)
        or not zone.startswith("zone.")
        or (state := hass.states.get(zone)) is None
        or state.state in {"unknown", "unavailable"}
        or any(type(state.attributes.get(k)) not in (float, int) for k in ("latitude", "longitude"))
    ):
        raise ValueError("Zone unavailable")
    return {
        **values,
        "latitude": state.attributes.get("latitude"),
        "longitude": state.attributes.get("longitude"),
    }


def _station_pair(report: TrafficRecord, prefix: str) -> tuple[str, str] | None:
    """Only join provider-assigned source pairs. Preserve leading zeroes in IDs."""
    source = report.attributes.get(f"{prefix}source")
    identifier = report.attributes.get(f"{prefix}source_id")
    if (
        not isinstance(source, str)
        or not source.strip()
        or type(identifier) not in (str, int)
        or not str(identifier).strip()
    ):
        return None
    return source.strip().casefold(), str(identifier).strip()


def _projection(
    scope: Scope, source: str, records: tuple[TrafficRecord, ...]
) -> tuple[int, tuple[TrafficRecord, ...], dict[str, str]]:
    """Keep filtering separate from the selection cap when explaining missing entities."""
    reasons: dict[str, str] = {}
    matches, selected = scope.project(source, records, excluded=reasons)
    selected_ids = {r.identifier for r in selected}
    rule = scope.rules.get(source)
    reserved = (rule.limit if rule else scope.record_limit) - len(selected)
    for record in matches:
        if record.identifier not in selected_ids:
            reasons[record.identifier] = "reserved" if reserved > 0 else "limit"
            reserved -= 1
    return len(matches), selected, reasons


def _catalog(
    snapshot: FeedSnapshot,
    search: str,
    cameras: FeedSnapshot | None = None,
    offset: int = 0,
    draft: Data | None = None,
) -> Data:
    """Expose an intentionally small, text-only picker with no camera URLs."""
    related: dict[tuple[str, str], str | None] = {}
    if cameras and cameras.is_available:
        for view in cameras.records:
            if pair := _station_pair(view, ""):
                related[pair] = None if pair in related else view.identifier
    records: list[Data] = []
    term = search.strip().casefold()
    scope = Scope.create(draft) if draft else None
    reasons: dict[str, str] = {}
    if scope and snapshot.records and snapshot.is_available:
        _, _, reasons = _projection(scope, snapshot.records[0].source, snapshot.records)
    total = 0
    for r in snapshot.records if snapshot.is_available else ():
        if term and term not in f"{r.identifier} {record_label(r)} {r.roadway or ''}".casefold():
            continue
        total += 1
        if total <= offset or len(records) >= (10 if r.source == "cameras" else 50):
            continue
        views = (
            [
                {
                    "id": str(v["id"]),
                    "title": get_public_value(str(v.get("description") or v["id"]))[:100],
                    "status": view_source(v)[0],
                }
                for v in (r.attributes.get("views") or ())[:64]
            ]
            if r.source == "cameras"
            else []
        )
        records.append({"id": r.identifier, "title": record_label(r), "views": views})
        if r.source == "cameras":
            records[-1]["omitted_views"] = len(r.attributes.get("views", ())) - len(views)
        if scope:
            if reason := reasons.get(r.identifier):
                records[-1]["reason"] = reason
            else:
                records[-1]["reasons"] = scope.match_reasons(r)
        if related and (station := _station_pair(r, "camera_")) and (camera_id := related.get(station)):
            records[-1]["camera_id"] = camera_id
    end = offset + len(records)
    return {
        "records": records,
        "available": snapshot.is_available,
        "total": total,
        "next_offset": end if end < total else None,
    }


def _favorite_issues(
    scope: Scope, source: str, selected: tuple[TrafficRecord, ...], reasons: dict[str, str]
) -> list[Data]:
    """A location can still exist after a specific pinned view is retired."""
    issues: list[Data] = []
    if rule := scope.rules.get(source):
        by_id = {r.identifier: r for r in selected}
        for key, requested in rule.pins.items():
            if key not in by_id:
                issues.append({"id": key, "reason": reasons.get(key, "missing_record")})
            elif source == "cameras":
                for view, problem in view_problems(by_id[key], requested):
                    issues.append({"id": key, "view": view, "reason": problem})
    return issues


def preview(options: Data, snapshots: dict[str, FeedSnapshot], previous: Data | None = None) -> Data:
    """Project an unsaved draft with exactly the same selection policy as a live scope."""
    scope = Scope.create(options)
    result: Data = {}
    warnings = []
    total = 1
    for source in options["sources"]:
        snap = snapshots.get(source)
        if snap is None or not snap.is_available:
            result[source] = dict.fromkeys(("matching", "selected", "entities", "excluded"))
            result[source].update(available=False, samples=[], reasons={}, favorites=[])
            warnings.append(f"{FEEDS[source].name} · pending")
            continue
        matching, selected, excluded = _projection(scope, source, snap.records)
        count = entity_count(scope, source, selected, options.get("trip_summaries", False))
        issues = _favorite_issues(scope, source, selected, excluded)
        if issues:
            warnings.append(f"{FEEDS[source].name} · {len(issues)} unavailable favorites")
        total += count
        result[source] = {
            "matching": matching,
            "selected": len(selected),
            "entities": count,
            "excluded": len(snap.records) - matching,
            "reasons": dict(Counter(excluded.values())),
            "favorites": issues,
            "available": True,
            "last_success": snap.last_success.isoformat() if snap.last_success else None,
            "samples": [
                {"id": r.identifier, "title": record_label(r), "reasons": scope.match_reasons(r)}
                for r in selected[:5]
            ],
        }
    if total >= 150:
        warnings.append("Large selection · consider a lower record limit")
    before = preview(previous, snapshots)["entities"] if previous and previous != options else total
    return {
        "feeds": result,
        "warnings": warnings,
        "entities": total,
        "previous_entities": before,
        "large_selection": total >= 150,
    }


def _options(entry: UdotConfigEntry) -> Data:
    """Expose options only. Legacy entries may omit the feed list."""
    options = {"sources": list(FEEDS), **{k: v for k, v in entry.options.items() if k in ALLOWED}}
    if options.get("mode") == "statewide" and "latitude" not in options:
        options.update(
            latitude=entry.runtime_data.scope.latitude, longitude=entry.runtime_data.scope.longitude
        )
    return options


async def execute(hass: HomeAssistant, msg: Data) -> Data:
    """Dispatch an already authenticated request without caching any browser drafts."""
    kind = msg["type"].split("/")[-1]
    if kind == "scopes":
        scopes = [
            {
                "entry_id": e.entry_id,
                "link_id": trip_link(e.entry_id),
                "title": e.title,
                "revision": e.modified_at.isoformat(),
                "metric": uses_metric(hass, e.options),
                "options": _options(e),
            }
            for e in hass.config_entries.async_entries(DOMAIN)
            if e.state is ConfigEntryState.LOADED
        ]
        return {
            "version": _ASSETS.rsplit("/", 1)[-1],
            "scopes": scopes,
            "feeds": {k: v.name for k, v in FEEDS.items()},
        }
    raw = hass.config_entries.async_get_entry(msg["entry_id"])
    if raw is None or raw.domain != DOMAIN or raw.state is not ConfigEntryState.LOADED:
        raise ValueError("Unavailable scope")
    entry = cast("UdotConfigEntry", raw)
    runtime = entry.runtime_data
    if kind == "health":
        return {"sources": runtime.lease.gateway.health(runtime.sources)}
    options = _options(entry)
    if kind == "export":
        return export_settings(options, msg["private"])
    if kind == "import":
        return {"options": await hass.async_add_executor_job(import_settings, options, msg["preset"])}
    if kind == "catalog":
        source = msg["source"]
        if source not in runtime.sources or len(msg.get("search", "")) > 128:
            raise ValueError("Invalid catalog")
        settings = None
        if "options" in msg:
            settings = await hass.async_add_executor_job(validate_options, zone_options(hass, msg["options"]))
            if entry.modified_at.isoformat() != msg.get("revision") or entry.runtime_data is not runtime:
                raise FileExistsError("Stale revision")
        available = runtime.lease.gateway.get_snapshots(runtime.sources)
        return await hass.async_add_executor_job(
            _catalog,
            available[source],
            msg.get("search", ""),
            available.get("cameras") if source == "weatherstations" else None,
            msg.get("offset", 0),
            settings,
        )
    if kind == "duplicate":
        title = msg["title"].strip()
        if (
            not title.isprintable()
            or not 1 <= len(title) <= 80
            or any(e.title.casefold() == title.casefold() for e in hass.config_entries.async_entries(DOMAIN))
        ):
            raise ValueError("Choose a unique title")
        revision = entry.modified_at
        options = await hass.async_add_executor_job(validate_options, zone_options(hass, options))
        if (
            entry.state is not ConfigEntryState.LOADED
            or entry.runtime_data is not runtime
            or revision != entry.modified_at
            or any(e.title.casefold() == title.casefold() for e in hass.config_entries.async_entries(DOMAIN))
        ):
            raise FileExistsError("Stale revision")
        copied = ConfigEntry(
            domain=DOMAIN,
            version=entry.version,
            minor_version=entry.minor_version,
            title=title,
            source=SOURCE_USER,
            unique_id=None,
            data={"api_key": entry.data["api_key"]},
            options=options,
            discovery_keys=MappingProxyType({}),
            subentries_data=None,
        )
        await hass.config_entries.async_add(copied)
        return {"entry_id": copied.entry_id}
    submitted = zone_options(hass, msg["options"])
    draft = await hass.async_add_executor_job(validate_options, submitted)
    if (
        entry.modified_at.isoformat() != msg["revision"]
        or entry.state is not ConfigEntryState.LOADED
        or entry.runtime_data is not runtime
    ):
        raise FileExistsError("Stale revision")
    if kind == "preview":
        snapshots = runtime.lease.gateway.get_snapshots(runtime.sources)
        return await hass.async_add_executor_job(preview, draft, snapshots, options)
    if hass.config_entries.async_update_entry(entry, options=draft):
        hass.config_entries.async_schedule_reload(entry.entry_id)
    return {"revision": entry.modified_at.isoformat()}


@websocket_api.require_admin
@websocket_api.async_response
async def _handle(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: Data) -> None:
    """Bound concurrent work. Never echo an invalid payload or a provider exception."""
    try:
        slots = hass.data[_WORKERS]
        if slots.locked():
            connection.send_error(msg["id"], "busy", "Please retry in a moment.")
            return
        async with slots:
            result = await execute(hass, msg)
    except FileExistsError:
        connection.send_error(msg["id"], "stale_revision", "Reload this scope before saving.")
    except ValueError, TypeError, KeyError, RecursionError, OverflowError:
        connection.send_error(msg["id"], "invalid_scope", "Check the scope and its filters.")
    else:
        connection.send_result(msg["id"], result)


async def async_setup_studio(hass: HomeAssistant) -> None:
    """One immutable path and one command registration per Home Assistant instance."""
    hass.data[_USERS] = set()
    hass.data[_WORKERS] = asyncio.Semaphore(3)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(_ASSETS, str(Path(__file__).parent / "www"), cache_headers=False)]
    )
    for kind, fields in _COMMANDS.items():

        @callback
        def handler(host: HomeAssistant, connection: websocket_api.ActiveConnection, msg: Data) -> None:
            """Each registration needs its own function metadata for schema validation."""
            _handle(host, connection, msg)

        command = websocket_api.websocket_command({probatio.Required("type"): f"{DOMAIN}/{kind}", **fields})(
            handler
        )
        websocket_api.async_register_command(hass, command)


async def async_show_studio(hass: HomeAssistant, entry: UdotConfigEntry) -> None:
    """Reference count the integration-wide resources across independent scopes."""
    if not entry.options.get("enhanced_ui", True):
        return
    users = hass.data[_USERS]
    if not users:
        await panel_custom.async_register_panel(
            hass=hass,
            frontend_url_path=_PANEL,
            webcomponent_name="udot-utah-panel",
            module_url=f"{_ASSETS}/panel.js",
            sidebar_title="UDOT Utah",
            sidebar_icon="mdi:road-variant",
            require_admin=True,
            config_panel_domain=DOMAIN,
            embed_iframe=False,
        )
        frontend.add_extra_js_url(hass, f"{_ASSETS}/loader.js")
    users.add(entry.entry_id)

    @callback
    def close() -> None:
        """Only the final user unloads the shared panel."""
        users.discard(entry.entry_id)
        if not users:
            frontend.async_remove_panel(hass, _PANEL)
            frontend.remove_extra_js_url(hass, f"{_ASSETS}/loader.js")

    entry.async_on_unload(close)
