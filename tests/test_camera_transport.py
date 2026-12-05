# Copyright 2026 - Foobucket

"""Verify camera assets without contacting UDOT or accepting arbitrary URLs."""

import asyncio
from base64 import b64decode
from collections import deque

import aiohttp
import pytest
from yarl import URL

from custom_components.udot_utah import camera

_ORIGIN = "https://www.udottraffic.utah.gov"
_URL = URL(f"{_ORIGIN}/map/Cctv/1")
# Minimal raster headers plus matching container markers exercise format and size checks.
_JPEG = bytes.fromhex("ffd8ffc0000b080001000101011100ffd9")
_PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jJ3sAAAAASUVORK5CYII="
)
_GIF = b64decode("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7")
_WEBP = b"RIFF\x16\0\0\0WEBPVP8X\x0a\0\0\0" + b"\0" * 10


class _Response:
    """Model the part of an aiohttp image response consumed by the transport."""

    def __init__(
        self, status=200, *, location=None, body=_PNG, content_type="image/png", declared_length=True
    ):
        self.status = status
        self.headers = {"Location": location} if location is not None else {}
        self.body = body
        self.content_type = content_type
        self.content_length = len(body) if declared_length else None
        self.content = self

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc_info):
        return None

    async def iter_chunked(self, chunk_size):
        for index in range(0, len(self.body), chunk_size):
            yield self.body[index : index + chunk_size]


class _Session:
    """Record image requests and return controlled responses or transport failures."""

    def __init__(self, *responses):
        self.responses = deque(responses)
        self.calls = []

    def get(self, url, **arguments):
        self.calls.append((url, arguments))
        response = self.responses.popleft()
        if isinstance(response, BaseException):
            raise response
        return response


@pytest.mark.parametrize(
    "url",
    [
        "http://www.udottraffic.utah.gov/map/Cctv/1",
        "https://example.invalid/map/Cctv/1",
        f"{_ORIGIN}:444/map/Cctv/1",
        "https://example@www.udottraffic.utah.gov/map/Cctv/1",
        f"{_ORIGIN}/map/Cctv/1?key=synthetic",
        f"{_ORIGIN}/map/Cctv/1#fragment",
        f"{_ORIGIN}/map/Cctv/1\n",
    ],
)
def test_rejects_unsafe_addresses(url):
    """Restrict camera assets to the approved credential-free HTTPS origins."""
    assert camera._snapshot_address(url) is None


@pytest.mark.parametrize(
    ("image", "media_type"),
    [(_JPEG, "image/jpeg"), (_PNG, "image/png"), (_GIF, "image/gif"), (_WEBP, "image/webp")],
)
def test_validate_raster_signatures_and_content_type(image, media_type):
    """Accept raster signatures and reject truncated or contradictory responses."""
    assert camera._validated_media_type(image, media_type) == media_type
    assert camera._validated_media_type(image, "application/octet-stream") == media_type
    assert camera._validated_media_type(image[:-1], media_type) is None
    assert camera._validated_media_type(image, "image/svg+xml") is None


def test_rejects_excessive_raster_dimensions():
    """Reject oversized decoded dimensions even if the body is small."""
    huge = _PNG[:16] + (5000).to_bytes(4, "big") * 2 + _PNG[24:]
    assert camera._validated_media_type(huge, "image/png") is None


@pytest.mark.asyncio
async def test_relative_redirect_and_oversized_streaming_body(monkeypatch):
    """Follow a safe relative redirect but stop on the streamed size limit."""
    session = _Session(_Response(302, location="/asset/current.png"), _Response(declared_length=False))
    monkeypatch.setattr(camera, "MAX_IMAGE_BYTES", len(_PNG) - 1)
    assert await camera._ImageTransport(session).async_image(_URL) is None
    assert [url for url, _ in session.calls] == [_URL, URL(f"{_ORIGIN}/asset/current.png")]
    assert all(
        arguments["allow_redirects"] is False and arguments.get("params") is None
        for _, arguments in session.calls
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("location", ["https://example.invalid/photo.png", "?token=synthetic"])
async def test_unsafe_redirect_is_never_requested(location):
    """Validate redirect destinations before making a second request."""
    session = _Session(_Response(302, location=location))
    assert await camera._ImageTransport(session).async_image(_URL) is None
    assert len(session.calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [aiohttp.ClientConnectionError, OSError, TimeoutError])
async def test_failure_is_cached_for_concurrent_camera_viewers(error):
    """Coalesce failing requests and use the brief negative cache afterwards."""
    session = _Session(error())
    transport = camera._ImageTransport(session)
    assert await asyncio.gather(transport.async_image(_URL), transport.async_image(_URL)) == [None, None]
    assert await transport.async_image(_URL) is None
    assert len(session.calls) == 1


@pytest.mark.parametrize("address", [None, "", f"{_ORIGIN}:abc/snapshot"])
def test_incomplete_camera_address(address):
    """Missing locations and invalid published ports cannot identify a still."""
    assert camera._snapshot_address(address) is None


def test_jpeg_markers_before_the_frame():
    """Skip header padding and metadata, then read the actual frame dimensions."""
    metadata = bytes.fromhex("ffffe000040001")
    assert camera._jpeg_size(_JPEG[:2] + metadata + _JPEG[2:]) == (1, 1)
    for body in (
        bytes.fromhex("ffd8ffda0002ffd9"),  # Scan begins before any frame.
        bytes.fromhex("ffd8ffe00010ffd9"),  # Incomplete metadata segment.
        bytes.fromhex("ffd8ffe00002ffd9"),  # Only metadata, with no frame.
    ):
        assert camera._validated_media_type(body, "image/jpeg") is None


@pytest.mark.parametrize(
    ("chunk", "payload", "dimensions"),
    [
        (b"VP8L", bytes.fromhex("2f01800000"), (2, 3)),
        (b"VP8 ", bytes.fromhex("1000009d012a12000700"), (18, 7)),
        (b"JUNK", bytes(6), None),
    ],
)
def test_webp_frame_variants(chunk, payload, dimensions):
    """Check dimensions for both frame formats and ignore non-image chunks."""
    frame = b"WEBP" + chunk + len(payload).to_bytes(4, "little") + payload
    if len(payload) % 2:
        frame += b"\0"
    body = b"RIFF" + len(frame).to_bytes(4, "little") + frame
    assert camera._webp_size(body) == dimensions


def test_image_cache_replacement_eviction_and_expiry(monkeypatch):
    """Replacements charge their actual size, and the least recent still expires first."""
    transport = camera._ImageTransport(_Session())
    monkeypatch.setattr(camera, "MAX_CACHE_BYTES", len(_PNG))
    other = _URL.with_path("/map/Cctv/2")
    jpeg = camera._Image(_JPEG, "image/jpeg")
    png = camera._Image(_PNG, "image/png")

    transport._remember(_URL, jpeg, 0)
    transport._remember(_URL, png, 1)
    assert transport._recent(_URL, 2).image == png
    transport._remember(other, jpeg, 2)
    assert transport._recent(_URL, 2) is None
    assert transport._recent(other, 2).image == jpeg
    assert transport._recent(other, 2 + camera.IMAGE_LIFETIME_SECONDS) is None


async def test_queue_timeout_can_retry_after_the_first_view_finishes(monkeypatch):
    """A waiting view can retry immediately after the download slot becomes free."""
    entered, release = asyncio.Event(), asyncio.Event()

    class PausedResponse(_Response):
        async def __aenter__(self):
            entered.set()
            await release.wait()
            return self

    monkeypatch.setattr(camera, "MAX_PARALLEL_IMAGES", 1)
    session = _Session(PausedResponse(), _Response())
    transport = camera._ImageTransport(session)
    other = _URL.with_path("/map/Cctv/2")
    active = asyncio.create_task(transport.async_image(_URL))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        monkeypatch.setattr(camera, "IMAGE_QUEUE_TIMEOUT_SECONDS", 0)
        assert await transport.async_image(other) is None
        assert len(session.calls) == 1
    finally:
        release.set()
        await active
    assert (await transport.async_image(other)).data == _PNG
    assert [url for url, _ in session.calls] == [_URL, other]


async def test_download_admission_and_redirect_limit(monkeypatch):
    """Admit only valid still addresses and stop after the allowed number of redirects."""
    session = _Session(_Response(302, location="/two"), _Response(302, location="/three"))
    transport = camera._ImageTransport(session)
    monkeypatch.setattr(camera, "MAX_REDIRECTS", 1)
    assert await transport.async_image(URL("https://example.invalid/still")) is None
    assert session.calls == []
    assert await transport.async_image(_URL) is None
    assert [url.path for url, _ in session.calls] == [_URL.path, "/two"]


async def test_camera_response_status_size_and_format():
    """Reject unavailable or unsuitable responses and accept the alternate JPEG MIME spelling."""
    responses = [
        _Response(404),
        _Response(content_type="text/plain"),
        _Response(),
        _Response(body=_JPEG, content_type="image/jpg"),
    ]
    responses[2].content_length = camera.MAX_IMAGE_BYTES + 1
    transport = camera._ImageTransport(_Session(*responses))
    for index in range(3):
        assert await transport.async_image(_URL.with_path(f"/map/Cctv/{index}")) is None
    image = await transport.async_image(_URL.with_path("/map/Cctv/3"))
    assert image.data == _JPEG
    assert image.media_type == "image/jpeg"
