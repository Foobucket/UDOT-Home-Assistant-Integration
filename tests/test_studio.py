# Copyright 2026 - Foobucket
"""Verify shared validation, exact selection and authorized editing on real Core."""

import asyncio
import json
from dataclasses import replace
from math import inf
from unittest.mock import Mock

import pytest
from homeassistant.components import websocket_api
from homeassistant.components.camera import async_get_image
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from test_home_assistant import _add_scope, _entity, hass, udot_api

from custom_components.udot_utah import camera, gateway, options, studio
from custom_components.udot_utah.definitions import DOMAIN
from custom_components.udot_utah.records import normalize_records
from custom_components.udot_utah.scope import Scope

__all__ = ["hass", "udot_api"]
_BASE = {"mode": "statewide", "sources": ["events"]}
_LINE = {"type": "LineString", "coordinates": [[-111.9 + i / 1000, 40.75] for i in range(120)]}


def _report(identifier=1, **extra):
    """Exercise UDOT's actual spelling of source keys."""
    return normalize_records(
        "events", [{"ID": identifier, "RoadwayName": "I-15", "Description": "Work", **extra}]
    )[0]


def test_filters_by_explicit_evidence():
    """Apply strict, closure, class, severity, mile and region filters together."""
    rule = {
        "strict": True,
        "direction": "northbound",
        "roads": "I-15",
        "mileposts": [220, 215],
        "full_closures_only": True,
        "severities": ["unknown"],
        "event_types": ["Construction"],
    }
    scope = Scope.create({**_BASE, "feed_options": {"events": rule, "alerts": {"regions": ["Northern"]}}})
    event = _report(
        MPStart="MP 222", MPEnd=218, DirectionOfTravel="N", IsFullClosure=True, EventType="construction"
    )
    good = replace(event, direction="N")
    assert scope.project("events", [good])[1] == (good,)
    for item in (
        replace(good, roadway=None),
        replace(good, direction=None),
        replace(good, attributes={}),
        replace(good, attributes={**good.attributes, "mp_end": "mile 218"}),
        replace(good, attributes={**good.attributes, "severity": "Low"}),
    ):
        assert not scope.project("events", [item])[0]
    regional = replace(good, source="alerts", attributes={"regions": ["northern"]})
    assert scope.project("alerts", [regional, replace(regional, attributes={})])[0] == (regional,)
    assert scope.distance_km(0, 0) is None and scope._order(good) == inf
    radius = Scope.create({"latitude": 40, "longitude": -111})
    assert radius.distance_km(-111, 40) == 0


def test_draft_geometry_order_and_favorites():
    """Keep route order for actions while reserving missing favorites' slots."""
    feature = {"type": "Feature", "geometry": _LINE, "properties": {"note": "Private"}}
    raw = {
        **_BASE,
        "mode": "corridor",
        "sources": ["events", "cameras"],
        "route_order": True,
        "buffer_mi": 1,
        "corridor": json.dumps(feature),
        "feed_options": {
            "events": {"limit": 3, "pins": [{"id": "2"}, {"id": "3"}]},
            "cameras": {"mode": "statewide", "pins": [{"id": "003", "views": ["02"]}]},
        },
    }
    draft = options.validate_options(raw)
    assert "Private" not in draft["corridor"]
    assert options.validate_options(draft) == draft
    scope = Scope.create(draft)
    late = _report(2, Longitude=-111.8, Latitude=40.75)
    early = _report(1, Longitude=-111.89, Latitude=40.75)
    line = replace(_report(4), geometry=(((-111.86, 40.75), (-111.82, 40.75)),))
    missing = _report(5)
    matches, selected = scope.project("events", [missing, late, early, line])
    assert matches == (early, line, late, missing)
    assert selected == (late, early)
    assert scope.views_for("003") == ("02",)
    assert scope.distance_km(-111.89, 40.75) == pytest.approx(0, abs=1e-6)
    preset = options.export_settings(draft, False)
    assert not (set(preset["options"]) & options.PRIVATE - options.PORTABLE)
    assert options.import_settings(_BASE, options.export_settings(draft, True)) == draft
    assert options.import_settings(draft, preset) == draft


@pytest.mark.parametrize(
    "detail",
    [
        {"sources": []},
        {"api_key": "forbidden"},
        {"unit_system": "bad"},
        {"zone": "sensor.home"},
        {"enhanced_ui": 1},
        {"freshness_minutes": {"snowplows": 0}},
        {"radius_km": 1, "radius_mi": 2},
        {"feed_options": []},
        {"feed_options": {"fake": {}}},
        {"sources": ["alerts"], "feed_options": {"alerts": {"severities": []}}},
        *[
            {"feed_options": {"events": v}}
            for v in (
                {"limit": 201},
                {"strict": 1},
                {"latitude": 0},
                {"pins": [1]},
                {"pins": [{"id": "1", "views": ["1"]}]},
                {"event_types": ["a", "a"]},
                {"mileposts": [1, 2]},
                {"pins": [{"id": "1"}, {"id": "1"}]},
            )
        ],
    ],
)
def test_invalid_options(detail):
    """Reject malformed filters instead of broadening the scope silently."""
    with pytest.raises(ValueError):
        options.validate_options({**_BASE, **detail})


def test_import_schema_and_size(monkeypatch):
    """Reject future versions, nested secrets and overlong normalized geometry."""
    base = options.export_settings(_BASE, True)
    for fields in ({"version": 2}, {"options": {"api_key": "private"}}):
        with pytest.raises(ValueError):
            options.import_settings(_BASE, {**base, **fields})
    monkeypatch.setattr(options, "MAX_CORRIDOR_TEXT", 1)
    with pytest.raises(ValueError):
        options.validate_options({**_BASE, "mode": "corridor", "corridor": json.dumps(_LINE)})


def test_preview_unavailable_and_large_catalog():
    """Distinguish an unloaded feed from an empty result."""
    records = tuple(_report(i) for i in range(90))
    snapshot = gateway.FeedSnapshot(records, True)
    assert len(studio._catalog(snapshot, "")["records"]) == 50
    assert studio._catalog(snapshot, "not present") == {"records": []}
    result = studio.preview(
        {**_BASE, "record_limit": 100, "sources": ["events", "alerts"]}, {"events": snapshot}
    )
    assert result["feeds"]["alerts"]["matching"] is None
    assert len(result["warnings"]) == 2


async def _command(instance, kind, **values):
    """Use the registered websocket command and its real schema."""
    command = f"{DOMAIN}/{kind}"
    msg = {"id": 1, "type": command, **values}
    handler, schema = instance.data[websocket_api.DOMAIN][command]
    connection = Mock()
    connection.user.is_admin = True
    handler(instance, connection, schema(msg) if schema else msg)
    await instance.async_block_till_done(wait_background_tasks=True)
    if connection.send_error.called:
        return connection.send_error.call_args.args[1]
    return connection.send_result.call_args.args[1]


async def test_real_editor_commands_and_conflicts(hass, udot_api):
    """Verify permission checks, dry runs, optimistic locking and non-secret copies."""
    entry = await _add_scope(hass, "Route", ["events", "cameras"], record_limit=5)
    with pytest.raises(Unauthorized):
        studio._handle(hass, Mock(user=None), {})
    listing = await _command(hass, "scopes")
    [item] = listing["scopes"]
    assert len(item["link_id"]) == 24 and item["link_id"] != item["entry_id"]
    assert "api_key" not in json.dumps(listing)
    base = {"entry_id": entry.entry_id}
    current = {**base, "options": item["options"], "revision": item["revision"]}
    assert await _command(hass, "preview", **{**current, "revision": "old"}) == "stale_revision"
    assert await _command(hass, "export", entry_id="unknown", private=False) == "invalid_scope"
    assert await _command(hass, "catalog", **base, source="unknown") == "invalid_scope"
    catalog = await _command(hass, "catalog", **base, source="cameras")
    assert "https" not in json.dumps(catalog) and catalog["records"][0]["views"][0]["id"] == "404"
    busy = hass.data[studio._WORKERS]
    async with busy, busy, busy:
        assert await _command(hass, "scopes") == "busy"
    preset = await _command(hass, "export", **base, private=False)
    assert "latitude" not in preset["options"]
    assert (await _command(hass, "import", **base, preset=preset))["options"] == entry.options
    original = await _command(hass, "preview", **current)
    assert original["entities"] == len(er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id))
    assert await _command(hass, "duplicate", **base, title=" route ") == "invalid_scope"
    copy = await _command(hass, "duplicate", **base, title="Other route")
    duplicate = hass.config_entries.async_get_entry(copy["entry_id"])
    assert duplicate.data == entry.data and duplicate.options == entry.options
    current["options"] = {
        **item["options"],
        "feed_options": {
            "cameras": {"pins": [{"id": "303", "views": ["405"]}]},
            "events": {"limit": 1, "pins": [{"id": "missing"}]},
        },
    }
    projected = await _command(hass, "preview", **current)
    assert projected["warnings"] and projected["feeds"]["events"]["selected"] == 0
    assert entry.options == item["options"]
    assert (await _command(hass, "apply", **current))["revision"] != current["revision"]
    assert entry.runtime_data.data["events"].selected == ()
    assert await _command(hass, "apply", **current) == "stale_revision"
    await hass.config_entries.async_remove(duplicate.entry_id)
    assert len(hass.data[studio._USERS]) == 1


async def test_zone_movement_failure_and_recovery(hass, udot_api):
    """Reload only on an actual move. An absent zone must never become statewide."""
    zone = "zone.work"
    attrs = {"latitude": 40.75, "longitude": -111.9}
    entry = await _add_scope(hass, "Linked", ["events"], record_limit=2)
    hass.states.async_set(zone, "0", attrs)
    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "zone": zone, "enhanced_ui": False}
    )
    await hass.config_entries.async_reload(entry.entry_id)
    runtime = entry.runtime_data
    assert not hass.data[studio._USERS]
    hass.states.async_set(zone, "1", attrs)
    await hass.async_block_till_done()
    assert runtime is entry.runtime_data
    hass.states.async_set(zone, "1", {**attrs, "latitude": 38.0})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not entry.runtime_data.data["events"].matches
    hass.states.async_remove(zone)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state == ConfigEntryState.SETUP_RETRY
    issue = f"missing_zone_{entry.entry_id}"
    registry = ir.async_get(hass)
    assert registry.async_get_issue(DOMAIN, issue)
    hass.states.async_set(zone, "0", attrs)
    await hass.config_entries.async_reload(entry.entry_id)
    assert not registry.async_get_issue(DOMAIN, issue)
    hass.config_entries.async_update_entry(entry, options=_BASE)
    await hass.config_entries.async_reload(entry.entry_id)
    assert studio._options(entry)["latitude"] == hass.config.latitude


async def test_public_camera_pool_and_image_health(hass, udot_api, monkeypatch):
    """Two scopes share one download. A cache hit is not a repeated capture."""
    reports, _, session = udot_api
    scopes = [await _add_scope(hass, title, ["cameras"], record_limit=5) for title in ("North", "South")]
    ids = [_entity(hass, e, "camera", "cameras:303:view:404").entity_id for e in scopes]
    await asyncio.gather(*(async_get_image(hass, i) for i in ids))
    assert len(session.requests) == 1
    transport = hass.data[camera._POOL]
    assert hass.states.get(ids[0]).attributes["image_status"] == "retrieved"
    await hass.config_entries.async_unload(scopes[0].entry_id)
    assert transport.users == 1
    transport._images.clear()
    await async_get_image(hass, ids[1])
    assert hass.states.get(ids[1]).attributes["image_status"] == "repeated"

    async def missing(_url):
        return None

    monkeypatch.setattr(transport, "async_image", missing)
    entity = hass.data["camera"].get_entity(ids[1])
    assert await entity.async_camera_image() is None
    assert hass.states.get(ids[1]).attributes["image_status"] == "failed"
    assert await entity.async_camera_image() is None
    reports["cameras"][0]["Views"][0]["Url"] = "https://www.udottraffic.utah.gov/new.png"
    await scopes[1].runtime_data.async_force_refresh()
    assert await entity.async_camera_image() is None
    assert "last_retrieved" not in entity.extra_state_attributes
    await hass.config_entries.async_unload(scopes[1].entry_id)
    assert camera._POOL not in hass.data and session.detached
    assert entity.extra_state_attributes["image_status"] == "unavailable"


def test_camera_links_reject_ambiguous_pairs():
    """An identifier without an unambiguous agency cannot imply camera coverage."""
    station = normalize_records(
        "weatherstations", [{"Id": 7, "CameraSource": "UDOT", "CameraSourceId": "001"}]
    )
    cameras = normalize_records(
        "cameras",
        [
            {"Id": 8, "Source": "udot", "SourceId": "001"},
            {"Id": 9, "Source": "UDOT", "SourceId": "001"},
            {"Id": 10},
        ],
    )
    feed = gateway.FeedSnapshot(station, True)
    assert (
        studio._catalog(feed, "", gateway.FeedSnapshot(cameras[:1], True))["records"][0]["camera_id"] == "8"
    )
    assert "camera_id" not in studio._catalog(feed, "", gateway.FeedSnapshot(cameras, True))["records"][0]


async def test_preview_key_reuse_and_zone_input(hass, udot_api):
    """Run a native setup with the first scope's key and preview only cached matches."""
    entry = await _add_scope(hass, "Base", ["events"], record_limit=3)
    flow = hass.config_entries.flow
    start = await flow.async_init(DOMAIN, context={"source": "user"})
    form = await flow.async_configure(
        start["flow_id"], {"reuse": entry.entry_id, "preset": "statewide", "preview": True}
    )
    assert form["step_id"] == "scope"
    amount = len(udot_api[1])
    check = await flow.async_configure(start["flow_id"], {"sources": ["events", "cameras"]})
    assert check["step_id"] == "preview" and "…" in check["description_placeholders"]["counts"]
    assert amount == len(udot_api[1])
    created = await flow.async_configure(start["flow_id"], {})
    await hass.async_block_till_done(wait_background_tasks=True)
    assert created["result"].data == entry.data
    initial = await flow.async_init(DOMAIN, context={"source": "user"})
    ident = initial["flow_id"]
    await flow.async_configure(ident, {"reuse": entry.entry_id})
    bad = await flow.async_configure(ident, {"sources": ["events"], "zone": "zone.missing"})
    assert bad["errors"] == {"base": "invalid_scope"}
    flow.async_abort(ident)
    edit = hass.config_entries.options
    form = await edit.async_init(entry.entry_id)
    await edit.async_configure(form["flow_id"], {"mode": "radius"})
    bad = await edit.async_configure(form["flow_id"], {"sources": ["events"], "zone": "zone.missing"})
    assert bad["errors"] == {"base": "invalid_scope"}
    edit.async_abort(form["flow_id"])


async def test_fair_credential_turns_and_cancellation(monkeypatch):
    """A batch of overdue feeds from one key must not crowd out other keys."""
    budget = gateway.RequestBudget()
    monkeypatch.setattr(gateway, "REQUEST_SPACING_SECONDS", 0.003)
    budget.next_start = asyncio.get_running_loop().time() + 0.005
    order = []

    async def poll(owner):
        await budget.async_reserve(is_key_check=False, owner=owner)
        order.append(owner)

    await asyncio.gather(*(poll(index) for index in range(5) for _ in range(3)))
    assert order == list(range(5)) * 3
    assert budget.waiting == 0


def test_invalid_legacy_extra_and_degenerate_route():
    """Do not silently drop future fields or accept a zero-length line on write."""
    from custom_components.udot_utah.config_flow import _settings

    _, error = _settings(
        "statewide",
        {"sources": ["events"], "location": {"latitude": 41, "longitude": -112}},
        "imperial",
        False,
        {"feed_options": {"events": {"future": True}}},
    )
    assert error == "invalid_scope"
    with pytest.raises(ValueError):
        options.validate_options(
            {
                **_BASE,
                "mode": "corridor",
                "corridor": {"type": "LineString", "coordinates": [[-112, 41], [-112, 41]]},
            }
        )


async def test_duplicate_aborts_if_source_changes(hass, udot_api, monkeypatch):
    """An edit during normalization invalidates a duplicate, even before reload."""
    entry = await _add_scope(hass, "Source", ["events"], record_limit=2)
    executor = hass.async_add_executor_job

    def edit_while_copying(host, func, *args):
        if func is options.validate_options:
            hass.config_entries.async_update_entry(entry, title="Changed")
        return executor(func, *args)

    monkeypatch.setattr(type(hass), "async_add_executor_job", edit_while_copying)
    with pytest.raises(FileExistsError):
        await studio.execute(hass, {"type": "duplicate", "title": "Duplicate", "entry_id": entry.entry_id})


@pytest.mark.parametrize("during", [True, False])
async def test_native_editor_revision(hass, udot_api, monkeypatch, during):
    """Saving from another tab supersedes a native form, including during validation."""
    from custom_components.udot_utah.config_flow import _settings

    entry = await _add_scope(hass, "Edit", ["events"], record_limit=3)
    flow = hass.config_entries.options
    current = await flow.async_init(entry.entry_id)
    ident = current["flow_id"]
    executor = hass.async_add_executor_job

    def competing_write(host, func, *args):
        if func is _settings:
            hass.config_entries.async_update_entry(entry, title="During")
        return executor(func, *args)

    if during:
        await flow.async_configure(ident, {"mode": "statewide"})
        monkeypatch.setattr(type(hass), "async_add_executor_job", competing_write)
        result = await flow.async_configure(ident, {"sources": ["alerts"]})
    else:
        hass.config_entries.async_update_entry(entry, title="Before")
        result = await flow.async_configure(ident, {"mode": "statewide"})
    assert result["reason"] == "stale_revision"
    assert entry.options["sources"] == ["events"]


async def test_notification_work_yields_without_dropping_a_change(hass, udot_api, monkeypatch):
    """Observe a full wave in the actual coordinator, beyond the 200-event bus cap."""
    from custom_components.udot_utah import changes

    reports, _, _ = udot_api
    entry = await _add_scope(hass, "Overflow", ["events"], record_limit=2)
    observed = []

    def notify(host, entry_id, source, record, *args):
        assert entry_id == entry.entry_id and host is hass
        if record and source == "events":
            observed.append(record.identifier)
            if len(observed) == 25:
                entry.runtime_data.async_update_listeners()

    monkeypatch.setattr(changes, "async_notify", notify)
    reports["events"] += [dict(reports["events"][0], ID=500 + i, IsFullClosure=True) for i in range(212)]
    await entry.runtime_data.async_force_refresh()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert len(observed) == len(set(observed)) == 212 and "711" in observed


def test_legacy_geometry_and_unknown_flags():
    """Support an older shape on read while recording only evidenced changes."""
    from custom_components.udot_utah import changes
    from custom_components.udot_utah.actions import _extra_features
    from custom_components.udot_utah.coordinator import ScopeFeed
    from custom_components.udot_utah.geo_location import _marker_position
    from custom_components.udot_utah.records import MalformedFeed

    alert = replace(_report(), source="alerts")
    assert changes._kind(alert, alert, None, False, "unknown", "unknown") is None
    assert changes._kind(alert, alert, None, True, "unknown", "unknown") is None
    assert Scope.create({**_BASE, "is_unlocated_included": False}).select([alert]) == ()
    bad = {"mode": "corridor", "corridor": {"type": "MultiLineString", "coordinates": []}}
    with pytest.raises(ValueError):
        Scope.create(bad)
    point = (-111, 40)
    # Existing corridors may repeat one vertex at a turn.
    legacy = Scope.create(
        {"mode": "corridor", "corridor": {"type": "LineString", "coordinates": [point, point, (-111, 41)]}}
    )
    assert legacy._order(replace(alert, longitude=-111, latitude=40)) == 0
    lines = replace(alert, geometry=((point, (-111, 41)), (point, (-111, 40.2))))
    assert _marker_position(lines) == pytest.approx((40.5, -111))
    plow = replace(alert, source="snowplows")
    assert not list(_extra_features(ScopeFeed(gateway.FeedSnapshot(), (plow,), (), {}), "snowplows"))
    for value in ("https://example.invalid/view", "camera?private=sample", "control\ncharacter"):
        with pytest.raises(MalformedFeed):
            _report(value)


async def test_old_calendar_window_and_disconnected_stream(hass, udot_api, monkeypatch):
    """Exclude windows that have ended and tolerate an already disconnected viewer."""
    from datetime import UTC, datetime, timedelta
    from unittest.mock import AsyncMock

    reports, _, _ = udot_api
    now = datetime.now(UTC)
    reports["events"][0].update(
        StartDate=int((now - timedelta(hours=3)).timestamp()),
        PlannedEndDate=int((now - timedelta(hours=2)).timestamp()),
    )
    entry = await _add_scope(hass, "Stream", ["events", "cameras"], record_limit=3)
    calendar = hass.data["calendar"].get_entity(
        _entity(hass, entry, "calendar", "events:published_windows").entity_id
    )
    events = await calendar.async_get_events(hass, now, now + timedelta(days=1))
    assert len(events) == 1
    entity = hass.data["camera"].get_entity(_entity(hass, entry, "camera", "cameras:303:view:404").entity_id)
    monkeypatch.setattr(camera.web.StreamResponse, "prepare", AsyncMock())
    monkeypatch.setattr(camera.TrafficCamera, "_async_write_frame", AsyncMock(side_effect=TimeoutError))
    await entity.handle_async_still_stream(Mock(transport=None), 30)


async def test_provider_delay_and_malformed_error_bounds(monkeypatch):
    """Oversize errors do not get parsed twice or rewrite another request's pause."""
    with pytest.raises(gateway.FeedError, match="invalid JSON"):
        gateway._parse_feed("alerts", bytearray(b"x" * (gateway.MAX_ERROR_BYTES + 100)), None)
    client = gateway.TrafficGateway(Mock(), "synthetic")

    async def limited(name):
        raise gateway._RateResponse(0)

    monkeypatch.setattr(client, "_async_request", limited)
    with pytest.raises(gateway._RateResponse):
        await client._async_read("events", is_key_check=False)
    assert client._budget.pause_until == -1


def test_statewide_recency_handles_mixed_epoch_sizes():
    """An older observation in milliseconds cannot outrank newer epoch seconds."""
    old = _report(1, LastUpdated=1700000000000)
    new = _report(2, LastUpdated=1700000001)
    assert Scope.create(_BASE).select((old, new)) == (new, old)
