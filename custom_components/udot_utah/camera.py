# Copyright 2026 - Foobucket

"""Discover published UDOT camera views and serve bounded still images."""

from __future__ import annotations

import asyncio
from collections import OrderedDict
from collections.abc import Callable, Coroutine, Iterator, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import partial
from hashlib import blake2s
from http import HTTPStatus
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import aiohttp
from aiohttp import web
from homeassistant.components.camera import Camera
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util.hass_dict import HassKey
from yarl import URL

from .definitions import DOMAIN
from .entities import EntitySpec, SelectedRecordEntity, async_discover_entities
from .inventory import snapshot_address as _snapshot_address
from .inventory import view_problems, view_source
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
IMAGE_CHUNK_BYTES = 64 * 1024

_SNAPSHOT_BOUNDARY = "udot-snapshot"
_IMAGE_ACCEPT = "image/jpeg, image/png, image/gif, image/webp"
_IMAGE_TYPES = frozenset({"image/jpeg", "image/png", "image/gif", "image/webp"})
_REDIRECTS = frozenset({301, 302, 303, 307, 308})
_JPEG_SIZE_MARKERS = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})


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
    fetched: datetime = field(default_factory=lambda: datetime.now(UTC), compare=False)
    digest: bytes = field(init=False, compare=False, repr=False)

    def __post_init__(self) -> None:
        """Compare frames without retaining an extra copy for every viewer."""
        object.__setattr__(self, "digest", blake2s(self.data, digest_size=16).digest())


@dataclass(frozen=True, slots=True)
class _RecentResult:
    """An expiring image or a brief retry delay when a request failed."""

    image: _Image | None
    expires_at: float
    completed: datetime = field(default_factory=lambda: datetime.now(UTC))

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
        """Keep a small instance-wide cache and cap concurrent HTTP work."""
        self._session = session
        self.users = 0
        self._images: OrderedDict[URL, _RecentResult] = OrderedDict()
        self._active: dict[URL, asyncio.Task[_Image | None]] = {}
        self._start_task = start_task
        self._cached_bytes = 0
        self._download_slots = asyncio.Semaphore(MAX_PARALLEL_IMAGES)

    def release(self) -> None:
        """Cancel pending work and dispose of cached frames after the last scope."""
        self.users -= 1
        if self.users:
            return
        for task in self._active.values():
            task.cancel()
        self._images.clear()
        self._cached_bytes = 0
        self._session.detach()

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
        """Retain data only inside the instance-wide entry and byte budgets."""
        lifetime = IMAGE_LIFETIME_SECONDS if image is not None else IMAGE_FAILURE_RETRY_SECONDS
        result = _RecentResult(image, now + lifetime)
        if (previous := self._images.pop(url, None)) is not None:
            self._cached_bytes -= previous.byte_count
        self._images[url] = result
        self._cached_bytes += result.byte_count
        while len(self._images) > MAX_CACHE_ENTRIES or self._cached_bytes > MAX_CACHE_BYTES:
            _, removed = self._images.popitem(last=False)
            self._cached_bytes -= removed.byte_count

    def failed_at(self, url: URL) -> datetime:
        """Replaying a cached failure must not advance the last attempted time."""
        recent = self._images.get(url)
        return recent.completed if recent and recent.image is None else datetime.now(UTC)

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

        def validate() -> _Image | None:
            kind = _validated_media_type(data, reported)
            return _Image(data, kind) if kind is not None else None

        return await asyncio.to_thread(validate)


def _published_views(record: TrafficRecord | None) -> Iterator[tuple[str, Mapping[str, object]]]:
    """Keep each published view identity even when temporarily disabled."""
    if record is None or record.source != "cameras":
        return
    for view in record.attributes.get("views") or ():
        yield str(view["id"]), view


@callback
def _watch_pins(hass: HomeAssistant, entry: UdotConfigEntry) -> None:
    """Raise one repair after the same view fails two distinct complete catalogs."""
    issue = f"missing_camera_views_{entry.entry_id}"
    coordinator = entry.runtime_data
    rule = coordinator.scope.rules.get("cameras")
    if "cameras" not in coordinator.sources or not rule or not rule.pins:
        ir.async_delete_issue(hass, DOMAIN, issue)
        return
    pins = rule.pins
    previous: datetime | None = None
    unresolved: set[tuple[str, str]] = set()

    @callback
    def check() -> None:
        nonlocal previous, unresolved
        feed = coordinator.get_feed("cameras")
        if not feed or not feed.is_available or feed.snapshot.last_success == previous:
            return
        previous = feed.snapshot.last_success
        missing = {
            (key, view)
            for key, requested in pins.items()
            if key in feed.selected_by_id
            for view, _ in view_problems(feed.selected_by_id[key], requested)
        }
        if absent := pins.keys() - feed.selected_by_id.keys():
            # A filtered-out location is still in the catalog. Only warn if
            # the source actually withdrew the pinned record.
            absent.difference_update(record.identifier for record in feed.snapshot.records)
            missing.update((key, "") for key in absent)
        if missing & unresolved:
            ir.async_create_issue(
                hass,
                DOMAIN,
                issue,
                config_entry_id=entry.entry_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="missing_camera_views",
            )
        else:
            ir.async_delete_issue(hass, DOMAIN, issue)
        unresolved = missing

    entry.async_on_unload(coordinator.async_add_listener(check))
    check()


class _InterruptedFrame(Exception):
    """The camera was removed while the client was receiving a multipart frame."""


class TrafficCamera(SelectedRecordEntity, Camera):
    """Expose a provider camera view with a stable scope and source identity."""

    _attr_brand = "UDOT"
    _attr_model = "Traffic camera view"
    # The UI needs retrieval time, but every successful download advances it.
    _unrecorded_attributes = frozenset({"last_retrieved", "last_failed", "image_revision"})

    def __init__(
        self,
        entry: UdotConfigEntry,
        record: TrafficRecord,
        view_id: str,
        transport: _ImageTransport,
    ) -> None:
        """Initialize the still-facing API and link it to the selected record."""
        Camera.__init__(self)
        super().__init__(entry, record, f"view:{view_id}", "snapshot", view_id=view_id)
        self._view_id = view_id
        self._transport = transport
        self._last_image: tuple[datetime, bytes] | None = None
        self._last_failed: datetime | None = None
        self._health = "not_requested"
        self._removed = asyncio.Event()
        self.async_on_remove(self._removed.set)
        self._address = self._image_address()
        self._revision = uuid4().hex

    @callback
    def _handle_coordinator_update(self) -> None:
        """Do not carry an image, clock or failure state to a replacement view."""
        if self._address != (address := self._image_address()):
            self._address = address
            self._revision = uuid4().hex
            self._last_image = self._last_failed = None
            self._health = "not_requested"
        super()._handle_coordinator_update()

    @callback
    def async_entity_id_changed(self, old_entity_id: str) -> None:
        """Opt into in-place renames without triggering camera removal."""
        super().async_entity_id_changed(old_entity_id)

    def _image_address(self) -> URL | None:
        """Read the current view URL from active scope data, without retaining a stale reference."""
        if self._removed.is_set() or self.coordinator.unloading:
            return None
        view = self._view(self.record)
        return view_source(view)[1] if view is not None else None

    def _view(self, record: TrafficRecord | None) -> Mapping[str, object] | None:
        """Look up the current provider view without depending on its position."""
        return next((view for view_id, view in _published_views(record) if view_id == self._view_id), None)

    @property
    def available(self) -> bool:
        """Report whether this enabled view still has an approved asset."""
        return super().available and self._image_address() is not None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Report retrieval time separately from the unknown capture time."""
        address = self._image_address()
        previous = self._last_image
        if address is None:
            return {"image_status": "unavailable"}
        details = {"image_status": self._health, "image_revision": self._revision}
        if previous:
            details["last_retrieved"] = previous[0].isoformat()
        if self._last_failed:
            details["last_failed"] = self._last_failed.isoformat()
        return details

    async def _async_snapshot(self) -> _Image | None:
        """Fetch a snapshot only while the same provider view is current."""
        if not super().available or (address := self._image_address()) is None:
            return None
        revision = self._revision
        try:
            image = await self._transport.async_image(address)
        except asyncio.CancelledError:
            # Entry unload cancels its shared download. End cleanly, but never
            # swallow cancellation of this caller (e.g. a browser disconnect).
            caller = asyncio.current_task()
            if not self._removed.is_set() or (caller is not None and caller.cancelling()):
                raise
            return None
        if address != self._image_address() or revision != self._revision or not super().available:
            return None
        previous = self._last_image
        if image is None:
            failed = self._transport.failed_at(address)
            if failed != self._last_failed:
                self._last_failed = failed
                self._health = "failed"
                self.async_write_ha_state()
        elif not previous or previous[0] != image.fetched:
            repeated = previous and previous[1] == image.digest
            self._health = "repeated" if repeated else "retrieved"
            self._last_image = (image.fetched, image.digest)
            self.async_write_ha_state()
        return image

    async def async_camera_image(self, width: int | None = None, height: int | None = None) -> bytes | None:
        """Serve one current still; Home Assistant can resize the returned image."""
        if (image := await self._async_snapshot()) is None:
            return None
        self.content_type = image.media_type
        return image.data

    async def _async_write_frame(
        self,
        response: web.StreamResponse,
        removed: asyncio.Task[bool],
        frame: _Image,
        *,
        changed: bool,
        address: URL | None,
        revision: str,
    ) -> bool:
        """Send one current frame, interrupting a stalled client on camera removal."""
        write_started = False

        async def write_current() -> bool:
            nonlocal write_started
            if not self.available or address != self._image_address() or revision != self._revision:
                return False
            # Each image can have a different validated type. Join once to avoid
            # a second full-size copy of the raster when adding the trailing CRLF.
            header = (
                f"--{_SNAPSHOT_BOUNDARY}\r\nContent-Type: {frame.media_type}\r\n"
                f"Content-Length: {len(frame.data)}\r\n\r\n"
            ).encode("ascii")
            part = b"".join((header, frame.data, b"\r\n"))
            write_started = True
            await response.write(part)
            if changed and self.available and address == self._image_address() and revision == self._revision:
                # Chromium paints one part behind. Send each change twice so it appears immediately.
                await response.write(part)
            return True

        writing = asyncio.create_task(write_current())
        try:
            done, _ = await asyncio.wait((writing, removed), return_when=asyncio.FIRST_COMPLETED)
            # A queued frame can be skipped cleanly. A partial frame cannot be
            # followed by a closing boundary because the client expects more bytes.
            if writing not in done and write_started:
                raise _InterruptedFrame
            return writing in done and writing.result()
        finally:
            writing.cancel()
            await asyncio.gather(writing, return_exceptions=True)

    async def handle_async_still_stream(self, request: web.Request, interval: float) -> web.StreamResponse:
        """Keep the camera dialog open with periodic snapshots."""
        address = self._image_address()
        revision = self._revision
        if (image := await self._async_snapshot()) is None:
            raise web.HTTPServiceUnavailable

        delay = max(IMAGE_LIFETIME_SECONDS, min(interval, MAX_STILL_STREAM_INTERVAL_SECONDS))
        response = web.StreamResponse(
            headers={"Content-Type": f"multipart/x-mixed-replace; boundary={_SNAPSHOT_BOUNDARY}"}
        )
        await response.prepare(request)

        async def poll_snapshot() -> _Image | None:
            """Keep polling independent of the deadline for replaying cached bytes."""
            await asyncio.sleep(delay)
            return await self._async_snapshot()

        loop = asyncio.get_running_loop()
        # Watch removal before either copy of the first frame can block. Start
        # the next provider poll only after the client accepts the first image.
        removed = asyncio.create_task(self._removed.wait())
        # The stream belongs to its starting URL, including every repeated frame.
        # A replacement provider view must open a new stream, even if B fails.
        write_frame = partial(self._async_write_frame, response, removed, address=address, revision=revision)
        poll = None
        try:
            if await write_frame(image, changed=True):
                deadline = loop.time() + STILL_STREAM_KEEPALIVE_SECONDS
                poll = asyncio.create_task(poll_snapshot())
            while poll is not None and self.available:
                done, _ = await asyncio.wait(
                    (removed, poll),
                    timeout=max(0, deadline - loop.time()),
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if not self.available:
                    break
                if poll in done:
                    snapshot = poll.result()
                    if snapshot is not None and snapshot != image:
                        if await write_frame(snapshot, changed=True):
                            image = snapshot
                            deadline = loop.time() + STILL_STREAM_KEEPALIVE_SECONDS
                        else:
                            break
                    poll = asyncio.create_task(poll_snapshot())
                if loop.time() >= deadline:
                    if not await write_frame(image, changed=False):
                        break
                    deadline = loop.time() + STILL_STREAM_KEEPALIVE_SECONDS

            async with asyncio.timeout(0.25):
                await response.write(f"--{_SNAPSHOT_BOUNDARY}--\r\n".encode("ascii"))
                await response.write_eof()
        except _InterruptedFrame, TimeoutError:
            if request.transport is not None:
                request.transport.abort()
        finally:
            removed.cancel()
            if poll is not None:
                poll.cancel()
                await asyncio.gather(poll, return_exceptions=True)
            await asyncio.gather(removed, return_exceptions=True)
        return response


_POOL = HassKey[_ImageTransport]("udot_utah.public_images")


async def async_setup_entry(
    hass: HomeAssistant, entry: UdotConfigEntry, _async_add_entities: AddEntitiesCallback
) -> None:
    """Create credential-free image transport and discover published views."""
    _watch_pins(hass, entry)
    if "cameras" not in entry.runtime_data.sources:
        return
    if (transport := hass.data.get(_POOL)) is None:
        # Only allowlisted public images without credentials, queries or cookies
        # reach this transport. Share memory and HTTP limits across all scopes.
        session = async_create_clientsession(
            hass, auto_cleanup=False, cookie_jar=aiohttp.DummyCookieJar(), trust_env=False
        )

        def start_download(download: _Download) -> asyncio.Task[_Image | None]:
            return hass.async_create_background_task(download, "UDOT camera snapshot", eager_start=False)

        transport = hass.data[_POOL] = _ImageTransport(session, start_download)
    transport.users += 1

    @callback
    def release() -> None:
        """Release the entry's claim even when initial entity setup fails."""
        transport.release()
        if not transport.users:
            del hass.data[_POOL]

    entry.async_on_unload(release)

    def describe(record: TrafficRecord) -> Iterator[EntitySpec]:
        """Create camera objects only when HA has not added their provider identity."""
        requested = entry.runtime_data.scope.views_for(record.identifier)
        for view_id, _ in _published_views(record):
            if requested and view_id not in requested:
                continue
            factory = partial(TrafficCamera, entry, record, view_id, transport)
            yield EntitySpec(f"view:{view_id}", factory)

    async_discover_entities(entry, describe)
