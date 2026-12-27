# Copyright 2026 - Foobucket

"""Exercise native Home Assistant flows, platforms and actions without UDOT credentials."""

from __future__ import annotations

import asyncio
from base64 import b64decode
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from json import dumps
from pathlib import Path
from shutil import copytree, ignore_patterns
from typing import Self

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from homeassistant import loader
from homeassistant.auth import auth_manager_from_config
from homeassistant.bootstrap import async_load_base_functionality
from homeassistant.components.camera import async_get_image
from homeassistant.config_entries import ConfigEntries, ConfigEntry, ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.unit_system import METRIC_SYSTEM
from yarl import URL

from custom_components.udot_utah import camera, gateway
from custom_components.udot_utah.definitions import DOMAIN, FEEDS
from custom_components.udot_utah.diagnostics import async_get_config_entry_diagnostics

_COMPONENTS = Path(__file__).resolve().parents[1] / "custom_components"
_TEST_KEY = "synthetic-key-used-only-in-tests"
_CAMERA_URL = "https://www.udottraffic.utah.gov/fixture.png"
_PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGPQCKj4DwADhAHwaWoWWwAAAABJRU5ErkJggg=="
)


@pytest.fixture
async def hass(tmp_path, monkeypatch) -> AsyncIterator[HomeAssistant]:
    """Use real Home Assistant helpers with an isolated configuration directory."""
    copytree(
        _COMPONENTS / DOMAIN, tmp_path / "custom_components" / DOMAIN, ignore=ignore_patterns("__pycache__")
    )
    instance = HomeAssistant(str(tmp_path))
    instance.config.latitude = 40.75
    instance.config.longitude = -111.9
    instance.config.time_zone = "America/Denver"
    instance.config.units = METRIC_SYSTEM
    instance.config.skip_pip = True
    loader.async_setup(instance)
    instance.config_entries = ConfigEntries(instance, {})

    async def no_server(_server) -> None:
        """Register real HTTP views without binding a public port on the test runner."""

    monkeypatch.setattr("homeassistant.components.http.server.HomeAssistantHTTP.async_bind", no_server)
    monkeypatch.setattr("homeassistant.components.http.server.HomeAssistantHTTP.start", no_server)
    # Avoid touching runner network interfaces and multicast sockets.
    monkeypatch.setattr("ifaddr.get_adapters", list)
    # The in-process HTTP client needs no external DNS or OS-specific resolver.
    monkeypatch.setattr("aiohttp.connector.DefaultResolver", aiohttp.ThreadedResolver)

    class LocalResolver(aiohttp.ThreadedResolver):
        """Provide Home Assistant's resolver cleanup hook without multicast initialization."""

        async def real_close(self) -> None:
            """Tear down the test resolver on Home Assistant shutdown."""
            await super().close()

    monkeypatch.setattr(
        "homeassistant.helpers.aiohttp_client._async_make_resolver", lambda _hass: LocalResolver()
    )
    try:
        await async_load_base_functionality(instance)
        await async_setup_component(instance, "network", {})
        instance.auth = await auth_manager_from_config(instance, [], [])
        yield instance
    finally:
        await instance.async_stop(force=True)
        await instance.async_block_till_done()


class _CameraResponse:
    """Supply a bounded fixture image through the camera client's HTTP interface."""

    status = HTTPStatus.OK
    content_type = "image/png"
    content_length = len(_PNG)

    @property
    def content(self) -> _CameraResponse:
        """Provide a small async byte stream."""
        return self

    async def iter_chunked(self, _size: int) -> AsyncIterator[bytes]:
        """Return the tiny fixture image in one chunk."""
        yield _PNG

    async def __aenter__(self) -> Self:
        """Enter the simulated HTTP response context."""
        return self

    async def __aexit__(self, *_error: object) -> None:
        """Complete the simulated HTTP response."""


class _CameraSession:
    """Capture image requests separately from UDOT metadata calls."""

    def __init__(self) -> None:
        """Collect requested view URLs for cache assertions."""
        self.requests: list[str] = []

    def detach(self) -> None:
        """Simulate releasing the shared HTTP connector."""
        self.detached = True

    def get(self, url: object, **options: object) -> _CameraResponse:
        """Reject unexpected transport options or image destinations."""
        self.requests.append(str(url))
        assert self.requests[-1] == _CAMERA_URL
        assert options["allow_redirects"] is False
        assert "params" not in options
        return _CameraResponse()


@pytest.fixture
def udot_api(monkeypatch):
    """Stub only metadata and imagery transports with synthetic UDOT-shaped data."""
    scheduled = datetime.now(UTC) + timedelta(hours=1)
    reports = {
        "events": [
            {
                "ID": 101,
                "Description": "Synthetic shoulder work",
                "RoadwayName": "I-15",
                "Latitude": 40.75,
                "Longitude": -111.9,
                "IsFullClosure": False,
            },
            {
                "ID": 102,
                "Description": "Synthetic ramp closure",
                "RoadwayName": "I-15",
                "Latitude": 40.77,
                "Longitude": -111.9,
                "IsFullClosure": True,
                "StartDate": int(scheduled.timestamp()),
                "PlannedEndDate": int((scheduled + timedelta(hours=1)).timestamp()),
            },
        ],
        "cameras": [
            {
                "Id": 303,
                "Location": "Synthetic I-15 camera",
                "Latitude": 40.75,
                "Longitude": -111.9,
                "Views": [{"Id": 404, "Url": _CAMERA_URL, "Status": "Enabled", "Description": "North view"}],
            }
        ],
        "weatherstations": [
            {
                "Id": 505,
                "StationName": "Synthetic weather station",
                "Latitude": 40.75,
                "Longitude": -111.9,
                "AirTemperature": "32 °F",
                "WindSpeedAvg": "0 mph",
                "SurfaceTemp": None,
            }
        ],
    }
    metadata_requests: list[str] = []
    camera_session = _CameraSession()

    async def request(_client, source: str) -> tuple[bytearray, str | None]:
        """Supply the provider's array shape or a selected failure, offline."""
        metadata_requests.append(source)
        result = reports.get(source, [])
        if isinstance(result, Exception):
            raise result
        return bytearray(dumps(result).encode()), None

    monkeypatch.setattr(gateway, "REQUEST_SPACING_SECONDS", 0)
    monkeypatch.setattr(gateway, "MIN_FORCED_AGE_SECONDS", 0)
    monkeypatch.setattr(gateway, "INITIAL_RETRY_SECONDS", 0)
    monkeypatch.setattr(gateway.TrafficGateway, "_async_request", request)
    monkeypatch.setattr(camera, "async_create_clientsession", lambda *_args, **_kwargs: camera_session)
    return reports, metadata_requests, camera_session


async def _add_scope(
    hass: HomeAssistant, title: str, sources: list[str], *, record_limit: int, unit_system: str = "imperial"
) -> ConfigEntry:
    """Configure an entry through its actual Home Assistant user flow."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["step_id"] == "user"
    flow_id = result["flow_id"]
    result = await hass.config_entries.flow.async_configure(
        flow_id, {"title": title, "api_key": _TEST_KEY, "mode": "radius", "unit_system": unit_system}
    )
    assert result["step_id"] == "scope"
    # Keep the fixture's physical radius fixed so different unit choices select the same reports.
    radius = {"radius_km": 15 * 1.609344} if "radius_km" in result["data_schema"]({}) else {"radius_mi": 15}
    result = await hass.config_entries.flow.async_configure(
        flow_id,
        {
            "location": {"latitude": 40.75, "longitude": -111.9},
            **radius,
            "sources": sources,
            "record_limit": record_limit,
            "is_unlocated_included": True,
            "roads": "",
            "direction": "all",
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    entry = result["result"]
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.state == ConfigEntryState.LOADED
    return entry


def _entity(hass: HomeAssistant, entry: ConfigEntry, domain: str, tail: str) -> er.RegistryEntry:
    """Find the exact entity registry identity within an integration entry."""
    registry = er.async_get(hass)
    return next(
        record
        for record in er.async_entries_for_config_entry(registry, entry.entry_id)
        if record.domain == domain and record.unique_id == f"{entry.entry_id}:{tail}"
    )


async def test_setup_platforms_actions_and_shared_gateway(hass, udot_api) -> None:
    """Publish six platforms, uncapped summaries, cached images, and key-shared feeds."""
    _, requests, camera_session = udot_api
    entry = await _add_scope(hass, "Commute", list(FEEDS), record_limit=1)
    assert set(requests) == set(FEEDS)
    registered = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    assert {item.domain for item in registered} == {
        "binary_sensor",
        "button",
        "calendar",
        "camera",
        "geo_location",
        "sensor",
    }
    count = _entity(hass, entry, "sensor", "events:matching")
    closure = _entity(hass, entry, "binary_sensor", "events:is_full_closure")
    assert hass.states.get(count.entity_id).state == "2"
    assert hass.states.get(count.entity_id).attributes["selected_records"] == 1
    assert hass.states.get(closure.entity_id).state == STATE_ON

    briefing = await hass.services.async_call(
        DOMAIN,
        "get_briefing",
        {"config_entry_id": entry.entry_id, "limit": 1},
        blocking=True,
        return_response=True,
    )
    assert briefing["sources"]["events"]["matching_records"] == 2
    assert briefing["sources"]["events"]["omitted_records"] == 1
    geometry = await hass.services.async_call(
        DOMAIN,
        "get_geojson",
        {"config_entry_id": entry.entry_id, "limit": 1},
        blocking=True,
        return_response=True,
    )
    assert geometry["type"] == "FeatureCollection"
    assert len(geometry["features"]) == 1
    assert geometry["omitted"] >= 1
    calendar = _entity(hass, entry, "calendar", "events:published_windows")
    upcoming = await hass.services.async_call(
        "calendar",
        "get_events",
        {"entity_id": calendar.entity_id, "duration": {"hours": 3}},
        blocking=True,
        return_response=True,
    )
    assert [item["summary"] for item in upcoming[calendar.entity_id]["events"]] == [
        "I-15 · Synthetic ramp closure"
    ]

    camera_entity = _entity(hass, entry, "camera", "cameras:303:view:404")
    first = await async_get_image(hass, camera_entity.entity_id)
    second = await async_get_image(hass, camera_entity.entity_id)
    assert first.content == second.content == _PNG
    assert first.content_type == "image/png"
    assert camera_session.requests == [_CAMERA_URL]

    second_entry = await _add_scope(hass, "Weekend", ["events"], record_limit=2)
    assert requests.count("events") == 1
    button = _entity(hass, second_entry, "button", "refresh")
    await hass.services.async_call("button", "press", {"entity_id": button.entity_id}, blocking=True)
    assert requests.count("events") == 2
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert second_entry.state == ConfigEntryState.LOADED


@pytest.mark.parametrize("query", [{}, {"interval": "0.5"}])
async def test_camera_dialog_refreshes_snapshots(hass, udot_api, monkeypatch, query) -> None:
    """The real camera pop-up route sends a first frame and a subsequent provider image."""
    _, _, session = udot_api
    gif = b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
    get = session.get

    class UpdatedResponse(_CameraResponse):
        content_type = "image/gif"
        content_length = len(gif)

        async def iter_chunked(self, _size: int) -> AsyncIterator[bytes]:
            yield gif

    def next_snapshot(url, **options):
        response = get(url, **options)
        if len(session.requests) == 2:
            response.status = HTTPStatus.SERVICE_UNAVAILABLE
        elif len(session.requests) > 2:
            return UpdatedResponse()
        return response

    monkeypatch.setattr(session, "get", next_snapshot)
    monkeypatch.setattr(camera, "IMAGE_LIFETIME_SECONDS", 0.01)
    monkeypatch.setattr(camera, "IMAGE_FAILURE_RETRY_SECONDS", 0.01)
    entry = await _add_scope(hass, "Camera dialog", ["cameras"], record_limit=1)
    item = _entity(hass, entry, "camera", "cameras:303:view:404")
    state = hass.states.get(item.entity_id)
    snapshot_url = URL(state.attributes["entity_picture"])
    stream_url = snapshot_url.with_path(
        f"/api/camera_proxy_stream/{item.entity_id}", keep_query=True
    ).update_query(query)

    assert state.attributes["supported_features"] == 0
    async with asyncio.timeout(5), TestClient(TestServer(hass.http.app, handler_cancellation=True)) as client:
        async with client.get(stream_url) as response:
            assert response.status == HTTPStatus.OK
            assert response.content_type == "multipart/x-mixed-replace"
            reader = aiohttp.MultipartReader.from_response(response)
            for kind, body in [("image/png", _PNG)] * 2 + [("image/gif", gif)] * 2:
                part = await reader.next()
                assert isinstance(part, aiohttp.BodyPartReader)
                assert part.headers["Content-Type"] == kind
                assert await part.read() == body

    assert session.requests == [_CAMERA_URL] * 3


@pytest.mark.parametrize("status", [HTTPStatus.OK, HTTPStatus.SERVICE_UNAVAILABLE])
async def test_camera_dialog_keeps_sending_frames_until_provider_changes(hass, udot_api, monkeypatch, status):
    """Keep one stream active through unchanged or failed polls and a pending recovery."""
    _, _, session = udot_api
    gif = b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
    recovery_started = asyncio.Event()
    release_recovery = asyncio.Event()
    get = session.get

    class RecoveryResponse(_CameraResponse):
        content_type = "image/gif"
        content_length = len(gif)

        async def __aenter__(self) -> Self:
            recovery_started.set()
            await release_recovery.wait()
            return self

        async def iter_chunked(self, _size: int) -> AsyncIterator[bytes]:
            yield gif

    def next_snapshot(url, **options):
        response = get(url, **options)
        if len(session.requests) == 2:
            response.status = status
        elif len(session.requests) >= 3:
            return RecoveryResponse()
        return response

    monkeypatch.setattr(session, "get", next_snapshot)
    monkeypatch.setattr(camera, "IMAGE_LIFETIME_SECONDS", 0.15)
    monkeypatch.setattr(camera, "IMAGE_FAILURE_RETRY_SECONDS", 0.15)
    monkeypatch.setattr(camera, "STILL_STREAM_KEEPALIVE_SECONDS", 0.04, raising=False)
    entry = await _add_scope(hass, "Camera keepalive", ["cameras"], record_limit=1)
    item = _entity(hass, entry, "camera", "cameras:303:view:404")
    picture = URL(hass.states.get(item.entity_id).attributes["entity_picture"])
    stream_url = picture.with_path(f"/api/camera_proxy_stream/{item.entity_id}", keep_query=True)

    async with asyncio.timeout(5), TestClient(TestServer(hass.http.app, handler_cancellation=True)) as client:
        async with client.get(stream_url) as response:
            assert response.status == HTTPStatus.OK
            reader = aiohttp.MultipartReader.from_response(response)

            async def next_part() -> tuple[str, bytes]:
                part = await reader.next()
                assert isinstance(part, aiohttp.BodyPartReader)
                return part.headers["Content-Type"], await part.read()

            for _ in range(2):
                assert await next_part() == ("image/png", _PNG)
            async with asyncio.timeout(0.12):
                assert await next_part() == ("image/png", _PNG)
            assert session.requests == [_CAMERA_URL]

            await recovery_started.wait()
            # Demand bytes beyond those already buffered while recovery is still blocked.
            received = response.content.total_bytes
            async with asyncio.timeout(0.12):
                while response.content.total_bytes == received:
                    assert await next_part() == ("image/png", _PNG)
            assert session.requests == [_CAMERA_URL] * 3

            release_recovery.set()
            while (part := await next_part()) == ("image/png", _PNG):
                pass
            assert part == ("image/gif", gif)
            assert await next_part() == ("image/gif", gif)


async def test_camera_endpoints_work_after_entity_id_rename(hass, udot_api) -> None:
    """Keep both HTTP endpoints working after rename and stop streaming on disable."""
    entry = await _add_scope(hass, "Renamed camera", ["cameras"], record_limit=1)
    item = _entity(hass, entry, "camera", "cameras:303:view:404")
    registry = er.async_get(hass)
    renamed = registry.async_update_entity(item.entity_id, new_entity_id="camera.commute_view")
    await hass.async_block_till_done()

    picture = URL(hass.states.get(renamed.entity_id).attributes["entity_picture"])
    assert picture.path == "/api/camera_proxy/camera.commute_view"
    stream_url = picture.with_path(f"/api/camera_proxy_stream/{renamed.entity_id}", keep_query=True)
    async with asyncio.timeout(5), TestClient(TestServer(hass.http.app, handler_cancellation=True)) as client:
        async with client.get(picture) as response:
            assert response.status == HTTPStatus.OK
            assert response.content_type == "image/png"
            assert await response.read() == _PNG
        async with client.get(stream_url) as response:
            assert response.status == HTTPStatus.OK
            reader = aiohttp.MultipartReader.from_response(response)
            for _ in range(2):
                part = await reader.next()
                assert isinstance(part, aiohttp.BodyPartReader)
                assert await part.read() == _PNG
            registry.async_update_entity(renamed.entity_id, disabled_by=er.RegistryEntryDisabler.USER)
            await hass.async_block_till_done()
            assert await reader.next() is None


@pytest.mark.parametrize("unload", [False, True])
@pytest.mark.parametrize("in_flight", [False, True])
async def test_camera_dialog_closes_when_entity_is_removed(
    hass, udot_api, monkeypatch, unload, in_flight
) -> None:
    """Stop an already-open HTTP stream on registry disable and config-entry unload."""
    _, _, session = udot_api
    entered = asyncio.Event()
    release = asyncio.Event()
    if in_flight:
        get = session.get

        class PausedResponse(_CameraResponse):
            async def __aenter__(self):
                entered.set()
                await release.wait()
                return self

        def pause_refresh(url, **options):
            response = get(url, **options)
            return PausedResponse() if len(session.requests) > 1 else response

        monkeypatch.setattr(session, "get", pause_refresh)
        monkeypatch.setattr(camera, "IMAGE_LIFETIME_SECONDS", 0.01)

    entry = await _add_scope(hass, "Removed camera", ["cameras"], record_limit=1)
    item = _entity(hass, entry, "camera", "cameras:303:view:404")
    picture = URL(hass.states.get(item.entity_id).attributes["entity_picture"])
    stream_url = picture.with_path(f"/api/camera_proxy_stream/{item.entity_id}", keep_query=True)
    async with asyncio.timeout(5), TestClient(TestServer(hass.http.app, handler_cancellation=True)) as client:
        async with client.get(stream_url) as response:
            assert response.status == HTTPStatus.OK
            reader = aiohttp.MultipartReader.from_response(response)
            for _ in range(2):
                part = await reader.next()
                assert isinstance(part, aiohttp.BodyPartReader)
                assert await part.read() == _PNG

            if in_flight:
                await entered.wait()
            try:
                if unload:
                    assert await hass.config_entries.async_unload(entry.entry_id)
                else:
                    registry = er.async_get(hass)
                    registry.async_update_entity(item.entity_id, disabled_by=er.RegistryEntryDisabler.USER)
                    await hass.async_block_till_done()
                assert await reader.next() is None
            finally:
                release.set()
    assert session.requests == [_CAMERA_URL] * (2 if in_flight else 1)


async def test_camera_discards_snapshot_if_url_changes_before_publication(
    hass, udot_api, monkeypatch
) -> None:
    """Do not publish a poll result whose validated URL changed before consumption."""
    _, _, session = udot_api
    gif = b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
    validated = asyncio.Event()
    release = asyncio.Event()
    snapshot = camera.TrafficCamera._async_snapshot
    address = camera.TrafficCamera._image_address
    changed = False
    calls = 0
    get = session.get
    write = web.StreamResponse.write
    writes = asyncio.Queue()

    async def capture_write(response, data):
        await write(response, data)
        writes.put_nowait(data)

    monkeypatch.setattr(web.StreamResponse, "write", capture_write)

    class UpdatedResponse(_CameraResponse):
        content_type = "image/gif"
        content_length = len(gif)

        async def iter_chunked(self, _size: int) -> AsyncIterator[bytes]:
            yield gif

    def next_snapshot(url, **options):
        response = get(url, **options)
        return UpdatedResponse() if len(session.requests) > 1 else response

    async def gated_snapshot(self):
        nonlocal calls
        result = await snapshot(self)
        calls += 1
        if calls == 2:
            validated.set()
            await release.wait()
        elif calls > 2:
            await asyncio.Future()
        return result

    def current_address(self):
        return URL("https://www.udottraffic.utah.gov/new.png") if changed else address(self)

    monkeypatch.setattr(session, "get", next_snapshot)
    monkeypatch.setattr(camera.TrafficCamera, "_async_snapshot", gated_snapshot)
    monkeypatch.setattr(camera.TrafficCamera, "_image_address", current_address)
    monkeypatch.setattr(camera, "IMAGE_LIFETIME_SECONDS", 0.01)
    monkeypatch.setattr(camera, "STILL_STREAM_KEEPALIVE_SECONDS", 0.1)
    entry = await _add_scope(hass, "Changing camera", ["cameras"], record_limit=1)
    item = _entity(hass, entry, "camera", "cameras:303:view:404")
    picture = URL(hass.states.get(item.entity_id).attributes["entity_picture"])
    stream_url = picture.with_path(f"/api/camera_proxy_stream/{item.entity_id}", keep_query=True)
    async with asyncio.timeout(5), TestClient(TestServer(hass.http.app, handler_cancellation=True)) as client:
        async with client.get(stream_url):
            await validated.wait()
            while not writes.empty():
                writes.get_nowait()
            changed = True
            release.set()
            # Neither the changed frame nor the old keepalive belongs to the new URL.
            assert await writes.get() == b"--udot-snapshot--\r\n"


@pytest.mark.parametrize("unload", [False, True])
@pytest.mark.parametrize(
    ("blocked_part", "changed"),
    [(1, False), (2, False), (3, False), (3, True), (4, True)],
    ids=["first", "first-copy", "keepalive", "update", "update-copy"],
)
async def test_camera_removal_cancels_blocked_frame(
    hass, udot_api, monkeypatch, unload, blocked_part, changed
) -> None:
    """Interrupt stalled clients on either copy of a frame and on idle replays."""
    entered = asyncio.Event()
    cancelled = asyncio.Event()
    finished = asyncio.Event()
    write = web.StreamResponse.write
    handler = camera.TrafficCamera.handle_async_still_stream
    calls = 0
    _, _, session = udot_api
    if changed:
        get = session.get
        gif = b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")

        class UpdatedResponse(_CameraResponse):
            content_type = "image/gif"
            content_length = len(gif)

            async def iter_chunked(self, _size: int) -> AsyncIterator[bytes]:
                yield gif

        def next_snapshot(url, **options):
            response = get(url, **options)
            return UpdatedResponse() if len(session.requests) > 1 else response

        monkeypatch.setattr(session, "get", next_snapshot)
        monkeypatch.setattr(camera, "IMAGE_LIFETIME_SECONDS", 0.01)

    async def blocked_write(response, data):
        nonlocal calls
        calls += 1
        if calls == blocked_part:
            entered.set()
            try:
                await asyncio.Future()
            finally:
                cancelled.set()
        await write(response, data)

    async def tracked_handler(self, request, interval):
        try:
            return await handler(self, request, interval)
        finally:
            finished.set()

    monkeypatch.setattr(web.StreamResponse, "write", blocked_write)
    monkeypatch.setattr(camera.TrafficCamera, "handle_async_still_stream", tracked_handler)
    monkeypatch.setattr(camera, "STILL_STREAM_KEEPALIVE_SECONDS", 2 if changed else 0.01)
    entry = await _add_scope(hass, "Blocked camera", ["cameras"], record_limit=1)
    item = _entity(hass, entry, "camera", "cameras:303:view:404")
    picture = URL(hass.states.get(item.entity_id).attributes["entity_picture"])
    stream_url = picture.with_path(f"/api/camera_proxy_stream/{item.entity_id}", keep_query=True)
    async with (
        asyncio.timeout(5),
        TestClient(TestServer(hass.http.app, handler_cancellation=False)) as client,
    ):
        async with client.get(stream_url):
            await entered.wait()
            if unload:
                assert await hass.config_entries.async_unload(entry.entry_id)
            else:
                er.async_get(hass).async_update_entity(
                    item.entity_id, disabled_by=er.RegistryEntryDisabler.USER
                )
                await hass.async_block_till_done()
            async with asyncio.timeout(0.5):
                await finished.wait()
            assert cancelled.is_set()
            assert session.requests == [_CAMERA_URL] * (2 if changed else 1)


@pytest.mark.parametrize("stage", ["first", "keepalive", "update"])
async def test_camera_removal_before_queued_write_closes_multipart(
    hass, udot_api, monkeypatch, stage
) -> None:
    """Do not publish a queued frame after removal, and close the writable response cleanly."""
    snapshot = camera.TrafficCamera._async_snapshot
    write_frame = camera.TrafficCamera._async_write_frame
    queued = asyncio.Event()
    first = True
    changed = stage == "update"
    writes = 0

    async def next_snapshot(self):
        nonlocal first
        if first:
            first = False
            return await snapshot(self)
        return camera._Image(b"updated frame", "image/png")

    async def remove_before_write(self, response, removed, frame, **kwargs):
        # Remove the camera between selecting and sending the requested frame.
        nonlocal writes
        writes += 1
        if writes == (1 if stage == "first" else 2):
            assert kwargs["changed"] is (stage != "keepalive")
            self._removed.set()
            queued.set()
        return await write_frame(self, response, removed, frame, **kwargs)

    monkeypatch.setattr(camera.TrafficCamera, "_async_snapshot", next_snapshot)
    monkeypatch.setattr(camera.TrafficCamera, "_async_write_frame", remove_before_write)
    monkeypatch.setattr(camera, "IMAGE_LIFETIME_SECONDS", 0.01 if changed else 30)
    monkeypatch.setattr(camera, "STILL_STREAM_KEEPALIVE_SECONDS", 2 if changed else 0.01)
    entry = await _add_scope(hass, "Removed before write", ["cameras"], record_limit=1)
    item = _entity(hass, entry, "camera", "cameras:303:view:404")
    picture = URL(hass.states.get(item.entity_id).attributes["entity_picture"])
    stream_url = picture.with_path(f"/api/camera_proxy_stream/{item.entity_id}", keep_query=True)
    async with asyncio.timeout(5), TestClient(TestServer(hass.http.app, handler_cancellation=True)) as client:
        async with client.get(stream_url) as response:
            assert response.status == HTTPStatus.OK
            reader = aiohttp.MultipartReader.from_response(response)
            for _ in range(0 if stage == "first" else 2):
                part = await reader.next()
                assert isinstance(part, aiohttp.BodyPartReader)
                assert await part.read() == _PNG
            await queued.wait()
            assert await reader.next() is None


@pytest.mark.parametrize("block_eof", [False, True])
async def test_camera_removal_aborts_blocked_closing_write(hass, udot_api, monkeypatch, block_eof) -> None:
    """A closing boundary or EOF stalled by backpressure has bounded lifetime."""
    finished = asyncio.Event()
    cancelled = asyncio.Event()
    write = web.StreamResponse.write
    eof = web.StreamResponse.write_eof
    handler = camera.TrafficCamera.handle_async_still_stream

    async def block():
        try:
            await asyncio.Future()
        finally:
            cancelled.set()

    async def blocked_write(response, data):
        if not block_eof and data == b"--udot-snapshot--\r\n":
            await block()
        await write(response, data)

    async def blocked_eof(response, data=b""):
        if block_eof and not cancelled.is_set():
            await block()
        await eof(response, data)

    async def tracked_handler(self, request, interval):
        try:
            return await handler(self, request, interval)
        finally:
            finished.set()

    monkeypatch.setattr(web.StreamResponse, "write", blocked_write)
    monkeypatch.setattr(web.StreamResponse, "write_eof", blocked_eof)
    monkeypatch.setattr(camera.TrafficCamera, "handle_async_still_stream", tracked_handler)
    entry = await _add_scope(hass, "Closing camera", ["cameras"], record_limit=1)
    item = _entity(hass, entry, "camera", "cameras:303:view:404")
    picture = URL(hass.states.get(item.entity_id).attributes["entity_picture"])
    stream_url = picture.with_path(f"/api/camera_proxy_stream/{item.entity_id}", keep_query=True)
    async with asyncio.timeout(5), TestClient(TestServer(hass.http.app, handler_cancellation=True)) as client:
        async with client.get(stream_url):
            er.async_get(hass).async_update_entity(item.entity_id, disabled_by=er.RegistryEntryDisabler.USER)
            await hass.async_block_till_done()
            async with asyncio.timeout(1):
                await finished.wait()
            assert cancelled.is_set()


async def test_camera_first_stream_request_ends_on_entry_unload(hass, udot_api, monkeypatch) -> None:
    """Return an HTTP error if entry unload cancels the first shared snapshot."""
    _, _, session = udot_api
    entered = asyncio.Event()
    get = session.get

    class PausedResponse(_CameraResponse):
        async def __aenter__(self) -> Self:
            entered.set()
            await asyncio.Future()
            return self  # pragma: no cover - entry unload cancels the pending download

    def pause_snapshot(url, **options):
        get(url, **options)
        return PausedResponse()

    monkeypatch.setattr(session, "get", pause_snapshot)
    entry = await _add_scope(hass, "Unloading camera", ["cameras"], record_limit=1)
    item = _entity(hass, entry, "camera", "cameras:303:view:404")
    picture = URL(hass.states.get(item.entity_id).attributes["entity_picture"])
    stream_url = picture.with_path(f"/api/camera_proxy_stream/{item.entity_id}", keep_query=True)
    async with asyncio.timeout(5), TestClient(TestServer(hass.http.app, handler_cancellation=True)) as client:
        async with asyncio.TaskGroup() as tasks:
            pending = tasks.create_task(client.get(stream_url))
            await entered.wait()
            assert await hass.config_entries.async_unload(entry.entry_id)
        async with pending.result() as response:
            assert response.status == HTTPStatus.SERVICE_UNAVAILABLE


async def test_failure_and_obsolete_registry_entries(hass, udot_api) -> None:
    """Keep stale reports through failures and preserve user customizations after removal."""
    reports, _, _ = udot_api
    reports["events"].append(
        {"ID": 103, "Description": "Synthetic bridge work", "Latitude": 40.76, "Longitude": -111.9}
    )
    entry = await _add_scope(hass, "Local roads", ["events"], record_limit=3)
    health = _entity(hass, entry, "binary_sensor", "events:feed_health")
    summary = _entity(hass, entry, "sensor", "events:matching")
    first_report = _entity(hass, entry, "sensor", "events:101:report")
    assert first_report.aliases == [er.COMPUTED_NAME]
    pinned_report = _entity(hass, entry, "sensor", "events:102:report")
    renamed_report = _entity(hass, entry, "sensor", "events:103:report")
    registry = er.async_get(hass)
    registry.async_update_entity(pinned_report.entity_id, name="Personal label")
    renamed_report = registry.async_update_entity(
        renamed_report.entity_id, new_entity_id="sensor.followed_bridge_work"
    )
    changes = []

    @callback
    def track_change(event) -> None:
        """Collect events emitted by the real Home Assistant event bus."""
        changes.append(event.data)

    stop_listening = hass.bus.async_listen(f"{DOMAIN}_report_changed", track_change)
    try:
        reports["events"] = gateway.FeedError("Synthetic outage")
        await entry.runtime_data.async_force_refresh()
        await hass.async_block_till_done(wait_background_tasks=True)
        assert hass.states.get(health.entity_id).state == STATE_OFF
        assert hass.states.get(summary.entity_id).state == STATE_UNAVAILABLE
        assert registry.async_get(first_report.entity_id) is not None
        assert changes == []
        unavailable = await hass.services.async_call(
            DOMAIN,
            "get_report",
            {"config_entry_id": entry.entry_id, "source": "events", "record_id": "101"},
            blocking=True,
            return_response=True,
        )
        assert unavailable["is_available"] is False
        assert unavailable["found"] is False
        assert unavailable["record"] is None

        reports["events"] = []
        await entry.runtime_data.async_force_refresh()
        # Execute the next poll immediately rather than waiting for the UI debouncer.
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done(wait_background_tasks=True)
        assert hass.states.get(health.entity_id).state == STATE_ON
        assert hass.states.get(summary.entity_id).state == "0"
        assert registry.async_get(first_report.entity_id) is None
        assert registry.async_get(pinned_report.entity_id).name == "Personal label"
        assert registry.async_get(renamed_report.entity_id).unique_id == renamed_report.unique_id
        removed = {event["record_id"] for event in changes if event["change"] == "removed"}
        assert removed == {"101", "102", "103"}
    finally:
        stop_listening()


async def test_report_lookup_filtered_actions_and_user_permissions(hass, udot_api) -> None:
    """Read uncapped report details while enforcing scope sources and entity read rights."""
    entry = await _add_scope(hass, "Restricted reports", ["events", "weatherstations"], record_limit=1)
    scope = {"config_entry_id": entry.entry_id}
    event = {**scope, "source": "events", "record_id": "102"}
    result = await hass.services.async_call(DOMAIN, "get_report", event, blocking=True, return_response=True)
    assert result["found"] is True
    assert result["record"]["id"] == "102"
    assert result["record"]["phase"] == "scheduled"
    assert result["record"]["published_windows"]

    missing = await hass.services.async_call(
        DOMAIN, "get_report", {**event, "record_id": "absent"}, blocking=True, return_response=True
    )
    assert missing["is_available"] is True
    assert missing["found"] is False
    assert missing["record"] is None

    for action, key in (("get_briefing", "sources"), ("get_geojson", "features")):
        filtered = await hass.services.async_call(
            DOMAIN, action, {**scope, "sources": ["weatherstations"]}, blocking=True, return_response=True
        )
        if action == "get_briefing":
            assert set(filtered[key]) == {"weatherstations"}
        else:
            assert [item["id"] for item in filtered[key]] == ["weatherstations:505"]

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "get_geojson", {**scope, "sources": ["restareas"]}, blocking=True, return_response=True
        )

    await hass.auth.async_create_user("Test owner")
    restricted_user = await hass.auth.async_create_user("Restricted test user", group_ids=[])
    assert not restricted_user.is_owner
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            "get_report",
            event,
            blocking=True,
            return_response=True,
            context=Context(user_id=restricted_user.id),
        )


async def test_options_reload_and_reauthentication_keep_ids(hass, udot_api) -> None:
    """Reload a scope and replace its credential without changing entity identities."""
    entry = await _add_scope(hass, "Canyon", ["events"], record_limit=1)
    summary_id = _entity(hass, entry, "sensor", "events:matching").entity_id

    form = await hass.config_entries.options.async_init(entry.entry_id)
    form = await hass.config_entries.options.async_configure(form["flow_id"], {"mode": "statewide"})
    assert form["step_id"] == "scope"
    result = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {
            "sources": ["events"],
            "record_limit": 2,
            "roads": "",
            "direction": "all",
            "is_unlocated_included": True,
        },
    )
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.options["mode"] == "statewide"
    assert _entity(hass, entry, "sensor", "events:matching").entity_id == summary_id

    form = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "reauth", "entry_id": entry.entry_id},
        data=dict(entry.data),
    )
    assert form["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        form["flow_id"], {"api_key": "synthetic-replacement"}
    )
    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.data["api_key"] == "synthetic-replacement"
    assert entry.state == ConfigEntryState.LOADED
    assert _entity(hass, entry, "sensor", "events:matching").entity_id == summary_id
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)
    serialized = dumps(diagnostics)
    assert _TEST_KEY not in serialized
    assert "synthetic-replacement" not in serialized
    assert "Synthetic ramp closure" not in serialized


@pytest.mark.parametrize(
    ("forecasts", "expected"),
    [
        ("Snow after midnight", "Snow after midnight"),
        ([{"Timeframe": "Day"}, {"Condition": "Wet"}], "Wet"),
    ],
)
async def test_mountain_pass_forecast_state(hass, udot_api, forecasts, expected) -> None:
    """Show the provider's plural Forecasts when current surface status is absent."""
    reports, _, _ = udot_api
    reports["mountainpasses"] = [{"Id": 606, "Name": "Synthetic pass", "Forecasts": forecasts}]
    entry = await _add_scope(hass, "Mountain route", ["mountainpasses"], record_limit=1)
    sensor = _entity(hass, entry, "sensor", "mountainpasses:606:report")
    assert hass.states.get(sensor.entity_id).state == expected
