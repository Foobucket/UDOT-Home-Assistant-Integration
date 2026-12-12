# Copyright 2026 - Foobucket

"""Discover published UDOT camera views and serve bounded still images."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Callable, Coroutine, Iterator, Mapping
from dataclasses import dataclass
from functools import partial
from http import HTTPStatus
from typing import TYPE_CHECKING, Any

import aiohttp
from aiohttp import web
from homeassistant.components.camera import Camera
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from yarl import URL

from .entities import STATE_TEXT_LIMIT, EntitySpec, SelectedRecordEntity, async_discover_entities
from .records import TrafficRecord

if TYPE_CHECKING:
    from . import UdotConfigEntry

PARALLEL_UPDATES = 0
IMAGE_LIFETIME_SECONDS = 30
MAX_STILL_STREAM_INTERVAL_SECONDS = 300
STILL_STREAM_KEEPALIVE_SECONDS = 40  # Leave headroom below a 60-second proxy read timeout.
IMAGE_FAILURE_RETRY_SECONDS = 5
IMAGE_TIMEOUT_SECONDS = 8
IMAGE_QUEUE_TIMEOUT_SECONDS = 8
MAX_IMAGE_BYTES = 4 * 1024 * 1024
MAX_CACHE_BYTES = 12 * 1024 * 1024
MAX_CACHE_ENTRIES = 32
MAX_IMAGE_PIXELS = 16_000_000
MAX_REDIRECTS = 3
MAX_PARALLEL_IMAGES = 4
MAX_URL_LENGTH = 4096
IMAGE_CHUNK_BYTES = 64 * 1024

_IMAGE_HOSTS = frozenset({"www.udottraffic.utah.gov", "udottraffic.utah.gov"})
_IMAGE_ACCEPT = "image/jpeg, image/png, image/gif, image/webp"
_IMAGE_TYPES = frozenset({"image/jpeg", "image/png", "image/gif", "image/webp"})
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_JPEG_SIZE_MARKERS = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})


def _snapshot_address(value: object, relative_to: URL | None = None) -> URL | None:
    """Accept only approved HTTPS origins, including each redirect target."""
    if not isinstance(value, str) or not 0 < len(value) <= MAX_URL_LENGTH:
        return None
    if "\\" in value or any(
        character.isspace() or ord(character) < 32 or ord(character) == 127 for character in value
    ):
        return None
    try:
        url = URL(value)
        if relative_to is not None:
            url = relative_to.join(url)
        if (
            url.scheme == "https"
            and url.host in _IMAGE_HOSTS
            and url.port == 443
            and "@" not in url.raw_authority
            and not url.raw_query_string
            and not url.raw_fragment
        ):
            return url
    except ValueError:
        return None
    return None


def _jpeg_size(data: bytes) -> tuple[int, int] | None:
    """Read a JPEG frame's dimensions from its bounded marker stream."""
    if not data.endswith(b"\xff\xd9"):
        return None
    position = 2
    while position + 4 < len(data) and data[position] == 0xFF:
        position += 1
        while position < len(data) and data[position] == 0xFF:
            position += 1
        if position + 2 >= len(data) or data[position] in (0, 0xD9, 0xDA):
            return None
        marker = data[position]
        position += 1
        length = int.from_bytes(data[position : position + 2], "big")
        if length < 2 or position + length > len(data):
            return None
        if marker in _JPEG_SIZE_MARKERS and length >= 8:
            return (
                int.from_bytes(data[position + 5 : position + 7], "big"),
                int.from_bytes(data[position + 3 : position + 5], "big"),
            )
        position += length
    return None


def _webp_size(data: bytes) -> tuple[int, int] | None:
    """Read dimensions of the three bounded WebP container variants."""
    if len(data) < 25 or int.from_bytes(data[4:8], "little") + 8 != len(data):
        return None
    chunk = data[12:16]
    if chunk == b"VP8X" and len(data) >= 30:
        return (
            1 + int.from_bytes(data[24:27], "little"),
            1 + int.from_bytes(data[27:30], "little"),
        )
    if chunk == b"VP8L" and data[20] == 0x2F:
        bits = int.from_bytes(data[21:25], "little")
        return 1 + (bits & 0x3FFF), 1 + ((bits >> 14) & 0x3FFF)
    if chunk == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
        return (
            int.from_bytes(data[26:28], "little") & 0x3FFF,
            int.from_bytes(data[28:30], "little") & 0x3FFF,
        )
    return None


def _validated_media_type(body: bytes, reported_type: str) -> str | None:
    """Check raster signatures, basic completeness, dimensions, and MIME types."""
    if body.startswith(b"\xff\xd8\xff"):
        media_type, dimensions = "image/jpeg", _jpeg_size(body)
    elif (
        len(body) >= 45
        and body.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        and body.endswith(b"\x00\x00\x00\x00IEND\xae\x42\x60\x82")
    ):
        media_type = "image/png"
        dimensions = int.from_bytes(body[16:20], "big"), int.from_bytes(body[20:24], "big")
    elif len(body) >= 14 and body.startswith((b"GIF87a", b"GIF89a")) and body.endswith(b"\x3b"):
        media_type = "image/gif"
        dimensions = int.from_bytes(body[6:8], "little"), int.from_bytes(body[8:10], "little")
    elif body.startswith(b"RIFF") and body[8:12] == b"WEBP":
        media_type, dimensions = "image/webp", _webp_size(body)
    else:
        return None
    if dimensions is None or not 0 < dimensions[0] * dimensions[1] <= MAX_IMAGE_PIXELS:
        return None
    return media_type if reported_type in {media_type, "application/octet-stream"} else None


@dataclass(frozen=True, slots=True)
class _Image:
    """A validated raster and its actual content type."""

    data: bytes
    media_type: str


@dataclass(frozen=True, slots=True)
class _RecentResult:
    """An expiring image or a brief retry delay when a request failed."""

    image: _Image | None
    expires_at: float

    @property
    def byte_count(self) -> int:
        """Count retained payload memory for the image LRU."""
        return len(self.image.data) if self.image is not None else 0


type _Download = Coroutine[Any, Any, _Image | None]


class _ImageTransport:
    """Bound independent camera traffic and reuse images across nearby requests."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        start_task: Callable[[_Download], asyncio.Task[_Image | None]] = asyncio.create_task,
    ) -> None:
        """Keep a small per-scope cache and cap concurrent HTTP work."""
        self._session = session
        self._images: OrderedDict[URL, _RecentResult] = OrderedDict()
        self._active: dict[URL, asyncio.Task[_Image | None]] = {}
        self._start_task = start_task
        self._cached_bytes = 0
        self._download_slots = asyncio.Semaphore(MAX_PARALLEL_IMAGES)

    def _recent(self, url: URL, now: float) -> _RecentResult | None:
        """Return a fresh cached result and evict an expired one."""
        result = self._images.get(url)
        if result is not None:
            if result.expires_at > now:
                self._images.move_to_end(url)
                return result
            self._cached_bytes -= self._images.pop(url).byte_count
        return None

    def _remember(self, url: URL, image: _Image | None, now: float) -> None:
        """Retain data only inside the per-scope entry and byte budgets."""
        lifetime = IMAGE_LIFETIME_SECONDS if image is not None else IMAGE_FAILURE_RETRY_SECONDS
        result = _RecentResult(image, now + lifetime)
        if (previous := self._images.pop(url, None)) is not None:
            self._cached_bytes -= previous.byte_count
        self._images[url] = result
        self._cached_bytes += result.byte_count
        while len(self._images) > MAX_CACHE_ENTRIES or self._cached_bytes > MAX_CACHE_BYTES:
            _, removed = self._images.popitem(last=False)
            self._cached_bytes -= removed.byte_count

    async def async_image(self, url: URL) -> _Image | None:
        """Coalesce callers without charging them for earlier copies of the same download."""
        if _snapshot_address(str(url)) != url:
            return None
        loop = asyncio.get_running_loop()
        if (recent := self._recent(url, loop.time())) is not None:
            return recent.image
        if (pending := self._active.get(url)) is None:
            pending = self._active[url] = self._start_task(self._async_fetch(url))
        # A canceled dashboard request must not cancel other callers' image.
        return await asyncio.shield(pending)

    async def _async_fetch(self, url: URL) -> _Image | None:
        """Apply a fresh transport timeout after the request gets a download slot."""
        try:
            try:
                async with asyncio.timeout(IMAGE_QUEUE_TIMEOUT_SECONDS):
                    await self._download_slots.acquire()
            except TimeoutError:
                # Local queue pressure is not evidence of a failing URL.
                return None
            try:
                async with asyncio.timeout(IMAGE_TIMEOUT_SECONDS):
                    image = await self._async_download(url)
            except aiohttp.ClientError, OSError, TimeoutError:
                image = None
            finally:
                self._download_slots.release()
            self._remember(url, image, asyncio.get_running_loop().time())
            return image
        finally:
            self._active.pop(url, None)

    async def _async_download(self, address: URL) -> _Image | None:
        """Revalidate capped redirects and read a bounded raster body."""
        for _ in range(MAX_REDIRECTS + 1):
            async with self._session.get(
                address,
                headers={"Accept": _IMAGE_ACCEPT, "Accept-Encoding": "identity"},
                allow_redirects=False,
                raise_for_status=False,
                auto_decompress=False,
            ) as response:
                if response.status in _REDIRECTS:
                    redirected = _snapshot_address(response.headers.get("Location"), address)
                    if redirected is None:
                        return None
                    address = redirected
                    continue
                if response.status != HTTPStatus.OK:
                    return None
                return await self._async_decode(response)
        return None

    @staticmethod
    async def _async_decode(response: aiohttp.ClientResponse) -> _Image | None:
        """Check size while receiving, then examine image headers off the loop."""
        if response.content_length is not None and response.content_length > MAX_IMAGE_BYTES:
            return None
        reported = response.content_type
        if reported == "image/jpg":
            reported = "image/jpeg"
        if reported not in _IMAGE_TYPES and reported != "application/octet-stream":
            return None
        received = bytearray()
        async for chunk in response.content.iter_chunked(IMAGE_CHUNK_BYTES):
            if len(received) + len(chunk) > MAX_IMAGE_BYTES:
                return None
            received.extend(chunk)
        data = bytes(received)
        kind = await asyncio.to_thread(_validated_media_type, data, reported)
        return _Image(data, kind) if kind is not None else None


def _published_views(record: TrafficRecord | None) -> Iterator[tuple[str, Mapping[str, object]]]:
    """Keep each published view identity even when temporarily disabled."""
    if record is None or record.source != "cameras":
        return
    for view in record.attributes.get("views") or ():
        yield str(view["id"]), view


def _view_name(record: TrafficRecord, view_id: str, view: Mapping[str, object]) -> str:
    """Prefer the current description without deriving identity from its text."""
    description = view.get("description")
    label = description.strip() if isinstance(description, str) else ""
    return f"{record.title} {label or f'View {view_id}'}"[:STATE_TEXT_LIMIT]


class TrafficCamera(SelectedRecordEntity, Camera):
    """Expose a provider camera view with a stable scope and source identity."""

    _attr_brand = "UDOT"
    _attr_model = "Traffic camera view"

    def __init__(
        self,
        entry: UdotConfigEntry,
        record: TrafficRecord,
        view_id: str,
        name: str,
        transport: _ImageTransport,
    ) -> None:
        """Initialize the still-facing API and link it to the selected record."""
        Camera.__init__(self)
        super().__init__(entry, record, f"view:{view_id}", name)
        self._view_id = view_id
        self._transport = transport
        self._removed = asyncio.Event()
        self.async_on_remove(self._removed.set)

    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Opt into in-place renames without triggering camera removal."""
        super().async_entity_id_changed(old_entity_id)

    def _image_address(self) -> URL | None:
        """Read the current view URL from active scope data, without retaining a stale reference."""
        if self._removed.is_set() or self.coordinator.unloading:
            return None
        view = self._view(self.record)
        if (
            view is not None
            and isinstance(status := view.get("status"), str)
            and status.strip().casefold() == "enabled"
        ):
            return _snapshot_address(view.get("url"))
        return None

    def _view(self, record: TrafficRecord | None) -> Mapping[str, object] | None:
        """Look up the current provider view without depending on its position."""
        return next((view for view_id, view in _published_views(record) if view_id == self._view_id), None)

    @property
    def name(self) -> str | None:
        """Follow descriptive provider changes without replacing the camera entity."""
        if (record := self.record) is not None and (view := self._view(record)) is not None:
            return _view_name(record, self._view_id, view)
        return super().name

    @property
    def available(self) -> bool:
        """Report whether this enabled view still has an approved asset."""
        return super().available and self._image_address() is not None

    async def _async_snapshot(self) -> _Image | None:
        """Fetch a snapshot only while the same provider view is current."""
        if not super().available or (address := self._image_address()) is None:
            return None
        try:
            image = await self._transport.async_image(address)
        except asyncio.CancelledError:
            # Entry unload cancels its shared download. End cleanly, but never
            # swallow cancellation of this caller (e.g. a browser disconnect).
            caller = asyncio.current_task()
            if not self._removed.is_set() or (caller is not None and caller.cancelling()):
                raise
            return None
        if address != self._image_address() or not super().available:
            return None
        return image

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        """Serve one current still; Home Assistant can resize the returned image."""
        if (image := await self._async_snapshot()) is None:
            return None
        self.content_type = image.media_type
        return image.data

    async def handle_async_still_stream(self, request: web.Request, interval: float) -> web.StreamResponse:
        """Refresh the camera pop-up with snapshots, not live video."""
        if (image := await self._async_snapshot()) is None:
            raise web.HTTPServiceUnavailable

        delay = max(IMAGE_LIFETIME_SECONDS, min(interval, MAX_STILL_STREAM_INTERVAL_SECONDS))
        boundary = "udot-snapshot"
        response = web.StreamResponse(headers={"Content-Type": f"multipart/x-mixed-replace; boundary={boundary}"})
        await response.prepare(request)

        async def write_frame(frame: _Image, *, changed: bool) -> None:
            # Unlike HA's fixed-MIME helper, each part uses the validated type of its own image.
            part = (
                f"--{boundary}\r\nContent-Type: {frame.media_type}\r\n"
                f"Content-Length: {len(frame.data)}\r\n\r\n"
            ).encode("ascii") + frame.data + b"\r\n"
            await response.write(part)
            if changed and self.available:
                # Chromium paints one part behind. Send each change twice so it appears immediately.
                await response.write(part)

        async def poll_snapshot() -> tuple[URL | None, _Image | None]:
            await asyncio.sleep(delay)
            address = self._image_address()
            return address, await self._async_snapshot()

        loop = asyncio.get_running_loop()
        if self.available:
            await write_frame(image, changed=True)
            deadline = loop.time() + STILL_STREAM_KEEPALIVE_SECONDS
            removed = asyncio.create_task(self._removed.wait())
            poll = asyncio.create_task(poll_snapshot())
            abort = False

            async def write_until_removed(
                frame: _Image, *, changed: bool, address: URL | None = None
            ) -> bool:
                """Abort a blocked client rather than strand the handler on removal."""
                write_started = False

                async def write_current() -> bool:
                    nonlocal write_started
                    if not self.available or (address is not None and address != self._image_address()):
                        return False
                    write_started = True
                    await write_frame(frame, changed=changed)
                    return True

                nonlocal abort
                writing = asyncio.create_task(write_current())
                try:
                    done, _ = await asyncio.wait((writing, removed), return_when=asyncio.FIRST_COMPLETED)
                    if writing in done:
                        return writing.result()
                    # A queued write skipped on removal can still close cleanly.
                    abort = write_started
                    return False
                finally:
                    writing.cancel()
                    await asyncio.gather(writing, return_exceptions=True)

            try:
                while self.available:
                    done, _ = await asyncio.wait(
                        (removed, poll),
                        timeout=max(0, deadline - loop.time()),
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                    if not self.available:
                        break
                    if poll in done:
                        address, snapshot = poll.result()
                        if snapshot is not None and snapshot != image and address is not None:
                            if await write_until_removed(snapshot, changed=True, address=address):
                                image = snapshot
                                deadline = loop.time() + STILL_STREAM_KEEPALIVE_SECONDS
                            elif abort:
                                return response
                        if not self.available:
                            break
                        poll = asyncio.create_task(poll_snapshot())
                    if loop.time() >= deadline:
                        # Replay validated bytes even during a pending download, without polling sooner.
                        if not await write_until_removed(image, changed=False):
                            if abort:
                                return response
                            break
                        deadline = loop.time() + STILL_STREAM_KEEPALIVE_SECONDS
            finally:
                removed.cancel()
                poll.cancel()
                await asyncio.gather(removed, poll, return_exceptions=True)
                if abort and request.transport is not None:
                    request.transport.abort()

        try:
            async with asyncio.timeout(0.25):
                await response.write(f"--{boundary}--\r\n".encode("ascii"))
                await response.write_eof()
        except TimeoutError:
            if request.transport is not None:
                request.transport.abort()
        return response


async def async_setup_entry(
    hass: HomeAssistant, entry: UdotConfigEntry, _async_add_entities: AddEntitiesCallback
) -> None:
    """Create credential-free image transport and discover published views."""
    if "cameras" not in entry.runtime_data.sources:
        return
    # HA's native client helper detaches this session when the active entry unloads.
    session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar(), trust_env=False)

    def start_download(download: _Download) -> asyncio.Task[_Image | None]:
        """Tie shared camera tasks to entry unload rather than individual viewers."""
        return entry.async_create_background_task(hass, download, "UDOT camera snapshot", eager_start=False)

    transport = _ImageTransport(session, start_download)

    def describe(record: TrafficRecord) -> Iterator[EntitySpec]:
        """Create camera objects only when HA has not added their provider identity."""
        for view_id, view in _published_views(record):
            factory = partial(
                TrafficCamera, entry, record, view_id, _view_name(record, view_id, view), transport
            )
            yield EntitySpec(f"view:{view_id}", factory)

    async_discover_entities(entry, describe)
