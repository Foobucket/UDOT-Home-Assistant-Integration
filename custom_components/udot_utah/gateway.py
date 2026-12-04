# Copyright 2026 - Foobucket

"""Fetch and cache UDOT metadata with one rolling request budget per key."""

import asyncio
import json
import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http import HTTPStatus
from math import isfinite
from typing import Never

import aiohttp

from .definitions import API_ORIGIN, FEEDS
from .records import MalformedFeed, TrafficRecord, normalize_records

REQUEST_SPACING_SECONDS = 6.1
REQUEST_TIMEOUT_SECONDS = 25
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
MAX_ERROR_BYTES = 4096
RESPONSE_CHUNK_BYTES = 64 * 1024
MAX_ATTEMPTS = 2
VALIDATION_FEED = "alerts"
DEFAULT_PAUSE_SECONDS = 60
INITIAL_RETRY_SECONDS = 30
MAX_RETRY_SECONDS = 300

AUTH_REJECTED = "UDOT rejected the developer API key"
RATE_PAUSED = "UDOT paused metadata requests"
_AUTH_HINTS = (
    "invalid api key",
    "invalid developer api key",
    "invalid developer key",
    "invalid key",
    "api key is required",
    "key is invalid",
    "key not found",
    "key does not exist",
    "expired api key",
    "unauthorized",
    "unauthorised",
)
_RATE_HINTS = ("too many requests", "rate limit", "throttl")
_XML_ERROR = re.compile(
    rb"\s*(?:<\?xml[^>]*\?>\s*)?<error>\s*<message>([^<>]{1,256})</message>\s*</error>\s*",
    re.IGNORECASE,
)


class FeedError(Exception):
    """A transport or payload problem safe to display without provider data."""


class AuthError(FeedError):
    """An explicit provider rejection of the developer credential."""


class _Retryable(FeedError):
    """An HTTP transport response eligible for another paced attempt."""


class _RateResponse(FeedError):
    """A throttle response with a provider-specified quiet period."""

    def __init__(self, delay: float = DEFAULT_PAUSE_SECONDS) -> None:
        """Store the delay without exposing the original header or response."""
        super().__init__(RATE_PAUSED)
        self.delay = delay


@dataclass(frozen=True, slots=True)
class FeedSnapshot:
    """Latest feed health, last complete records, and successful fetch time."""

    records: tuple[TrafficRecord, ...] = ()
    is_available: bool = False
    last_success: datetime | None = None
    error: str | None = None


@dataclass(slots=True)
class _FeedSlot:
    """Serialize one feed independently from all other feeds for this key."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    snapshot: FeedSnapshot = FeedSnapshot()
    attempts_failed: int = 0
    completed_at: float = -1.0
    due_at: float = -1.0

    def succeeded(self, records: tuple[TrafficRecord, ...], current: float, ttl: int) -> None:
        """Publish a complete successful array and start a new cache lifetime."""
        self.snapshot = FeedSnapshot(records, is_available=True, last_success=datetime.now(UTC))
        self.attempts_failed = 0
        self.completed_at = current
        self.due_at = current + ttl

    def failed(self, reason: str, current: float, resume_at: float = -1.0) -> None:
        """Keep all prior good records and back off this feed independently."""
        self.snapshot = replace(self.snapshot, is_available=False, error=reason)
        self.completed_at = current
        self.attempts_failed += 1
        retry = min(MAX_RETRY_SECONDS, INITIAL_RETRY_SECONDS * 2 ** min(self.attempts_failed - 1, 4))
        self.due_at = max(current + retry, resume_at)


def _retry_after(header: str | None) -> float:
    """Read Retry-After as delay seconds or an absolute HTTP date."""
    if not header:
        return DEFAULT_PAUSE_SECONDS
    try:
        delay = float(header)
    except ValueError:
        try:
            instant = parsedate_to_datetime(header)
            delay = (instant.replace(tzinfo=instant.tzinfo or UTC) - datetime.now(UTC)).total_seconds()
        except ValueError, OverflowError, TypeError:
            return DEFAULT_PAUSE_SECONDS
    return max(REQUEST_SPACING_SECONDS, delay) if isfinite(delay) else DEFAULT_PAUSE_SECONDS


def _invalid_json_number(_: str) -> Never:
    """Reject nonstandard infinity and NaN tokens before normalization."""
    raise ValueError("nonstandard JSON number")


def _error_message(payload: object) -> str | None:
    """Find a recognized message field in the provider's JSON error envelope."""
    if isinstance(payload, dict):
        envelope = {name.casefold(): value for name, value in payload.items()}
        payload = envelope.get("message", envelope.get("error"))
        if isinstance(payload, dict):
            payload = next((value for name, value in payload.items() if name.casefold() == "message"), None)
    return payload if isinstance(payload, str) else None


def _raise_provider_error(message: str | None, retry_after: str | None = None) -> None:
    """Raise a safe error only for a provider message with a known meaning."""
    if not message:
        return
    normalized = " ".join(message.casefold().split()).rstrip(".")
    if normalized in _AUTH_HINTS:
        raise AuthError(AUTH_REJECTED)
    if normalized.startswith(_RATE_HINTS):
        raise _RateResponse(_retry_after(retry_after))


def _read_error_body(body: bytearray) -> str | None:
    """Recognize JSON or UDOT's XML envelope without evaluating XML entities."""
    if match := _XML_ERROR.fullmatch(body):
        return match[1].decode("utf-8", errors="replace")
    try:
        return _error_message(json.loads(body))
    except ValueError, RecursionError:
        return None


async def _async_bounded_body(response: aiohttp.ClientResponse, limit: int) -> bytearray | None:
    """Read at most the configured body limit plus a chunk to detect overflow."""
    if response.content_length is not None and response.content_length > limit:
        return None
    body = bytearray()
    async for chunk in response.content.iter_chunked(min(RESPONSE_CHUNK_BYTES, limit + 1)):
        if len(body) + len(chunk) > limit:
            return None
        body.extend(chunk)
    return body


def _parse_feed(source: str, body: bytearray) -> tuple[TrafficRecord, ...]:
    """Decode and validate one bounded response outside Home Assistant's loop."""
    try:
        payload = json.loads(body, parse_constant=_invalid_json_number)
        if not isinstance(payload, list) and len(body) <= MAX_ERROR_BYTES:
            _raise_provider_error(_error_message(payload))
        return normalize_records(source, payload)
    except MalformedFeed as err:
        raise FeedError(str(err)) from None
    except ValueError, RecursionError:
        raise FeedError("UDOT returned invalid JSON metadata") from None


class TrafficGateway:
    """Coordinate feed-specific caches and a shared start-time request quota."""

    def __init__(self, session: aiohttp.ClientSession, api_key: str) -> None:
        """Use the supplied Home Assistant session and keep the key private."""
        self._session = session
        self._api_key = api_key.strip()
        if not self._api_key:
            raise AuthError("Enter a UDOT developer API key")
        self._slots = {feed: _FeedSlot() for feed in FEEDS}
        self._quota_lock = asyncio.Lock()
        self._next_start = -1.0
        self._provider_pause = -1.0
        self._is_key_rejected = False

    async def async_validate(self) -> None:
        """Check one documented feed under the same quota as regular updates."""
        started = asyncio.get_running_loop().time()
        snapshot = await self._async_get_feed(VALIDATION_FEED, started, is_forced=True, is_key_check=True)
        if not snapshot.is_available:
            raise FeedError(snapshot.error or "UDOT did not return an available feed")

    async def async_refresh(self, sources: Iterable[str], *, force: bool = False) -> dict[str, FeedSnapshot]:
        """Update due feeds while coalescing overlapping callers for each source.

        Parallel workers share one start-time limiter. Slow HTTP responses and
        JSON parsing can overlap other paced requests. Cancellation stops this
        caller's work, and no detached polling job can outlive the caller.
        """
        names = tuple(dict.fromkeys(sources))
        if any(source not in FEEDS for source in names):
            raise ValueError("Unknown UDOT feed")
        if self._is_key_rejected:
            raise AuthError(AUTH_REJECTED)

        started = asyncio.get_running_loop().time()
        try:
            async with asyncio.TaskGroup() as batch:
                pending = {
                    name: batch.create_task(self._async_get_feed(name, started, is_forced=force))
                    for name in names
                }
        except* AuthError:
            raise AuthError(AUTH_REJECTED) from None
        return {name: task.result() for name, task in pending.items()}

    async def _async_get_feed(
        self,
        name: str,
        started: float,
        *,
        is_forced: bool,
        is_key_check: bool = False,
    ) -> FeedSnapshot:
        """Acquire a per-feed slot and replace its snapshot only after validation."""
        loop = asyncio.get_running_loop()
        slot = self._slots[name]
        async with slot.lock:
            if self._is_key_rejected and not is_key_check:
                raise AuthError(AUTH_REJECTED)
            if slot.completed_at >= started or (not is_forced and loop.time() < slot.due_at):
                return slot.snapshot
            try:
                records = await self._async_read(name, is_key_check=is_key_check)
            except AuthError:
                self._reject_key()
                raise
            except _RateResponse as err:
                # A recently successful feed remains current when a request
                # could not start because another feed was throttled.
                current = loop.time()
                if not (slot.snapshot.is_available and current < slot.due_at and err.delay == 0):
                    slot.failed(str(err), current, self._provider_pause)
            except FeedError as err:
                slot.failed(str(err), loop.time())
            else:
                if self._is_key_rejected and not is_key_check:
                    raise AuthError(AUTH_REJECTED)
                self._is_key_rejected = False
                slot.succeeded(records, loop.time(), FEEDS[name].interval)
            return slot.snapshot

    def _reject_key(self) -> None:
        """Make every shared feed unavailable without discarding its last data."""
        self._is_key_rejected = True
        for slot in self._slots.values():
            slot.snapshot = replace(slot.snapshot, is_available=False, error=AUTH_REJECTED)
            slot.due_at = -1.0

    async def _async_reserve_start(self, *, is_key_check: bool) -> None:
        """Wait to start one attempt and respect new throttle or auth state."""
        loop = asyncio.get_running_loop()
        async with self._quota_lock:
            delay = self._next_start - loop.time()
            if delay > 0 and self._provider_pause <= loop.time():
                await asyncio.sleep(delay)
            current = loop.time()
            if self._is_key_rejected and not is_key_check:
                raise AuthError(AUTH_REJECTED)
            if current < self._provider_pause:
                raise _RateResponse(delay=0)
            self._next_start = current + REQUEST_SPACING_SECONDS

    async def _async_read(self, name: str, *, is_key_check: bool) -> tuple[TrafficRecord, ...]:
        """Retry transient HTTP failures and remember any pause immediately."""
        for attempt in range(MAX_ATTEMPTS):
            try:
                await self._async_reserve_start(is_key_check=is_key_check)
                body = await self._async_request(name)
                return await asyncio.to_thread(_parse_feed, name, body)
            except _RateResponse as err:
                if err.delay:
                    self._provider_pause = max(
                        self._provider_pause, asyncio.get_running_loop().time() + err.delay
                    )
                raise
            except aiohttp.ClientError, TimeoutError, OSError, _Retryable:
                if attempt + 1 == MAX_ATTEMPTS:
                    raise FeedError("UDOT could not complete the metadata request") from None
        raise FeedError("UDOT could not complete the metadata request")

    async def _async_request(self, name: str) -> bytearray:
        """Read bounded identity-encoded JSON from the fixed HTTPS origin."""
        async with self._session.get(
            f"{API_ORIGIN}{FEEDS[name].path}",
            params={"key": self._api_key, "format": "json"},
            headers={"Accept": "application/json", "Accept-Encoding": "identity"},
            allow_redirects=False,
            raise_for_status=False,
            auto_decompress=False,
            timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT_SECONDS),
        ) as response:
            status = response.status
            if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN):
                raise AuthError(AUTH_REJECTED)
            if status == HTTPStatus.TOO_MANY_REQUESTS:
                raise _RateResponse(_retry_after(response.headers.get("Retry-After")))
            if status == HTTPStatus.REQUEST_TIMEOUT or status >= HTTPStatus.INTERNAL_SERVER_ERROR:
                raise _Retryable("UDOT could not process the metadata request")
            # UDOT can reject a developer key with an XML error despite the JSON request.
            if (
                status == HTTPStatus.BAD_REQUEST
                and (error_body := await _async_bounded_body(response, MAX_ERROR_BYTES)) is not None
            ):
                _raise_provider_error(_read_error_body(error_body), response.headers.get("Retry-After"))
            if status != HTTPStatus.OK:
                raise FeedError(f"UDOT metadata returned HTTP {status}")
            if (body := await _async_bounded_body(response, MAX_RESPONSE_BYTES)) is None:
                raise FeedError("UDOT metadata exceeded the response size limit")
            return body
