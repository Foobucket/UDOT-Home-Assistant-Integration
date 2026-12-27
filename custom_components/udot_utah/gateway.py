# Copyright 2026 - Foobucket

"""Cache metadata by key and pace all downloads on one Home Assistant instance."""

import asyncio
import json
import logging
import random
import re
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from http import HTTPStatus
from math import isfinite
from typing import Never

import aiohttp

from .definitions import API_ORIGIN, FEEDS
from .records import MalformedFeed, ParsedFeed, TrafficRecord, normalize_feed
from .reports import ReportWindow, get_report_windows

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
MAX_PROVIDER_PAUSE_SECONDS = 7 * 86400
KEY_TRUST_SECONDS = 600
MIN_FORCED_AGE_SECONDS = 30
_COUNTER_LIMIT = 2**31 - 1
# A shorter scheduling deadline moves driving conditions ahead of less
# time-sensitive feeds. It never changes expiry, rate limits or retry policy.
_DEPARTURE_PRIORITY = {
    "events": 0,
    "alerts": 1,
    "roadconditions": 2,
    "weatherstations": 3,
    "mountainpasses": 4,
    "forecast": 5,
}

AUTH_REJECTED = "UDOT rejected the developer API key"
RATE_PAUSED = "UDOT paused metadata requests"
INCOMPLETE_FEED = "UDOT supplied an incomplete feed"
_LOGGER = logging.getLogger(__name__)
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
    rb"\s*(?:<\?xml[^>]*\?>\s*)?<error(?:\s+[^<>]*)?>\s*(.*?)</error>\s*",
    re.IGNORECASE | re.DOTALL,
)
_XML_MESSAGE = re.compile(
    rb"<message(?:\s+[^<>]*)?>\s*(?:<!\[CDATA\[([^<>]{1,256})\]\]>|([^<>]{1,256}))\s*</message>",
    re.IGNORECASE,
)


class FeedError(Exception):
    """A transport or payload problem safe to display without provider data."""

    def __init__(self, message: str, *, row_count: int | None = None, rejected_rows: int = 0) -> None:
        """Keep safe completeness counts when an array could not be accepted."""
        super().__init__(message)
        self.row_count = row_count
        self.rejected_rows = rejected_rows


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


class _ProviderPause(FeedError):
    """An active shared pause prevented an HTTP attempt from starting."""


type ScheduleIndex = tuple[tuple[ReportWindow, ...], tuple[tuple[TrafficRecord, ReportWindow], ...]]


@dataclass(frozen=True, slots=True)
class FeedSnapshot:
    """Latest feed health, last complete records, and successful fetch time."""

    records: tuple[TrafficRecord, ...] = ()
    is_available: bool = False
    last_success: datetime | None = None
    error: str | None = None
    row_count: int | None = None
    rejected_rows: int = 0
    last_received: datetime | None = None
    _schedules: dict[str, ScheduleIndex] = field(default_factory=dict, init=False, repr=False, compare=False)

    def schedule_index(
        self, record: TrafficRecord, previous: tuple[ReportWindow, ...] | None
    ) -> ScheduleIndex:
        """Share immutable windows for overlapping trips only during this snapshot.

        Matching workers can race to compute a new row. Both obtain the same
        tuple via setdefault. A replacement snapshot always starts a fresh index.
        """
        key = record.identifier
        if (known := self._schedules.get(key)) is not None:
            return known
        windows = get_report_windows(record) if previous is None else previous
        return self._schedules.setdefault(key, (windows, tuple((record, window) for window in windows)))


@dataclass(slots=True)
class _FeedSlot:
    """Serialize one feed independently from all other feeds for this key."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    snapshot: FeedSnapshot = FeedSnapshot()
    authoritative_records: tuple[TrafficRecord, ...] = ()
    attempts_failed: int = 0
    completed_at: float = -1.0
    due_at: float = -1.0
    requests_started: int = 0
    cache_hits: int = 0
    response_bytes: int | None = None
    response_ms: int | None = None

    def merged(self, parsed: ParsedFeed) -> tuple[TrafficRecord, ...]:
        """Compare large immutable tuples and merge partial observations off the loop."""
        previous = self.snapshot
        records = parsed.records
        if parsed.rejected_rows:
            # Retain the last complete array and overlay only this observation.
            # Merging previous partial overlays would accumulate IDs unboundedly.
            retained = {record.identifier: record for record in self.authoritative_records}
            retained.update((record.identifier, record) for record in records)
            records = tuple(retained.values())
        return previous.records if previous.records == records else records

    def publish(
        self, parsed: ParsedFeed, records: tuple[TrafficRecord, ...], current: float, ttl: int
    ) -> None:
        """Commit a prepared generation atomically after rechecking authentication."""
        previous = self.snapshot
        received = datetime.now(UTC)
        is_complete = parsed.rejected_rows == 0
        if is_complete:
            self.authoritative_records = records
        self.snapshot = FeedSnapshot(
            records=records,
            is_available=is_complete,
            last_success=received if is_complete else previous.last_success,
            error=None if is_complete else INCOMPLETE_FEED,
            row_count=parsed.row_count,
            rejected_rows=parsed.rejected_rows,
            last_received=received,
        )
        self.attempts_failed = 0
        self.completed_at = current
        self.due_at = current + ttl

    def failed(self, error: FeedError, current: float, resume_at: float = -1.0) -> None:
        """Keep all prior good records and back off this feed independently."""
        self.snapshot = replace(
            self.snapshot,
            is_available=False,
            error=str(error),
            row_count=self.snapshot.row_count if error.row_count is None else error.row_count,
            rejected_rows=self.snapshot.rejected_rows if error.row_count is None else error.rejected_rows,
        )
        self.completed_at = current
        self.attempts_failed = min(_COUNTER_LIMIT, self.attempts_failed + 1)
        retry = min(MAX_RETRY_SECONDS, INITIAL_RETRY_SECONDS * 2 ** min(self.attempts_failed - 1, 4))
        # Spread retries after a shared outage without shortening a provider pause.
        retry = min(MAX_RETRY_SECONDS, retry + random.uniform(0, retry / 10))
        self.due_at = max(current + retry, resume_at)

    def defer(self, current: float, resume_at: float) -> None:
        """Wait for the shared pause without counting an unstarted request as a failure."""
        if self.snapshot.is_available and current < self.due_at:
            # A manual refresh blocked by the pause leaves a current cache healthy.
            return
        self.snapshot = replace(self.snapshot, is_available=False, error=RATE_PAUSED)
        self.completed_at = current
        self.due_at = max(self.due_at, resume_at)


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
    if not isfinite(delay) and not header.strip().isdigit():
        return DEFAULT_PAUSE_SECONDS
    if delay < 0 and header.strip().startswith("-"):
        return DEFAULT_PAUSE_SECONDS
    if delay > MAX_PROVIDER_PAUSE_SECONDS:
        _LOGGER.warning("UDOT requested a pause longer than the maximum recovery interval")
    return min(MAX_PROVIDER_PAUSE_SECONDS, max(REQUEST_SPACING_SECONDS, delay))


def _invalid_json_number(_: str) -> Never:
    """Reject nonstandard infinity and NaN tokens before normalization."""
    raise ValueError("nonstandard JSON number")


def _unique_fields(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """A repeated field could silently replace a closure flag, ID or time window."""
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate JSON field")
    return fields


def _error_message(payload: object) -> str | None:
    """Find a recognized message field in the provider's JSON error envelope."""
    if isinstance(payload, dict):
        envelope = {name.casefold(): value for name, value in payload.items()}
        payload = envelope.get("message") or envelope.get("error")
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
    if (match := _XML_ERROR.fullmatch(body)) and (message := _XML_MESSAGE.search(match[1])):
        return (message[1] or message[2]).decode("utf-8", errors="replace")
    try:
        return _error_message(json.loads(body, object_pairs_hook=_unique_fields))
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


def _parse_feed(source: str, body: bytearray, retry_after: str | None) -> ParsedFeed:
    """Decode and validate one bounded response outside Home Assistant's loop."""
    try:
        payload = json.loads(body, parse_constant=_invalid_json_number, object_pairs_hook=_unique_fields)
        if not isinstance(payload, list) and len(body) <= MAX_ERROR_BYTES:
            _raise_provider_error(_error_message(payload), retry_after)
        return normalize_feed(source, payload)
    except MalformedFeed as err:
        raise FeedError(str(err), row_count=err.row_count, rejected_rows=err.rejected_rows) from None
    except ValueError, RecursionError:
        if len(body) <= MAX_ERROR_BYTES:
            _raise_provider_error(_read_error_body(body), retry_after)
        raise FeedError("UDOT returned invalid JSON metadata") from None


@dataclass(eq=False, slots=True)
class _Ticket:
    """A single paced start, ordered by urgency within a credential."""

    validation: bool
    deadline: float
    ready: asyncio.Event = field(default_factory=asyncio.Event)


class RequestBudget:
    """Round-robin across active credentials, allowing a fast but bounded key check."""

    def __init__(self) -> None:
        """No timer task outlives the caller that reserves a start."""
        self.next_start = -1.0
        self.pause_until = -1.0
        self._queues: OrderedDict[object, list[_Ticket]] = OrderedDict()
        self._last_check = False

    @property
    def waiting(self) -> int:
        """Report pressure without disclosing credentials or their names."""
        return sum(map(len, self._queues.values()))

    def pause(self, seconds: float) -> None:
        """Store an absolute monotonic deadline. Polls fail fast during long pauses."""
        now = asyncio.get_running_loop().time()
        self.pause_until = max(self.pause_until, now + min(seconds, MAX_PROVIDER_PAUSE_SECONDS))

    def _head(self) -> _Ticket:
        """Age slower feeds to the front even when events are continuously forced."""
        if not self._last_check:
            for group in self._queues.values():
                for ticket in group:
                    if ticket.validation:
                        return ticket
        return min(next(iter(self._queues.values())), key=lambda t: t.deadline)

    async def async_reserve(self, *, is_key_check: bool, owner: object = None, priority: int = 0) -> None:
        """Only the head waits on the clock. A newly arrived validation can take its turn."""
        loop = asyncio.get_running_loop()
        ticket = _Ticket(is_key_check, loop.time() + priority)
        self._queues.setdefault(owner, []).append(ticket)
        try:
            while True:
                now = loop.time()
                if now < self.pause_until:
                    raise _ProviderPause(RATE_PAUSED)
                if self._head() is not ticket:
                    ticket.ready.clear()
                    await ticket.ready.wait()
                elif (delay := self.next_start - now) > 0:
                    await asyncio.sleep(delay)
                else:
                    self.next_start = now + REQUEST_SPACING_SECONDS
                    self._last_check = is_key_check
                    self._queues.move_to_end(owner)
                    return
        finally:
            group = self._queues[owner]
            group.remove(ticket)
            if not group:
                del self._queues[owner]
            if self._queues:
                self._head().ready.set()


class TrafficGateway:
    """Coordinate feed-specific caches and a shared start-time request quota."""

    def __init__(
        self, session: aiohttp.ClientSession, api_key: str, budget: RequestBudget | None = None
    ) -> None:
        """Use the supplied Home Assistant session and keep the key private."""
        self._session = session
        self._api_key = api_key.strip()
        if not self._api_key:
            raise AuthError("Enter a UDOT developer API key")
        self._slots = {feed: _FeedSlot() for feed in FEEDS}
        self._budget = budget if budget is not None else RequestBudget()
        self._is_key_rejected = False
        self._key_confirmed_at: float | None = None

    def get_snapshots(self, sources: Iterable[str]) -> dict[str, FeedSnapshot]:
        """Read cached feed state on the event loop without starting a request."""
        return {name: self._slots[name].snapshot for name in sources}

    def publishable_snapshots(self, sources: Iterable[str]) -> dict[str, FeedSnapshot]:
        """Recheck shared credentials after asynchronous requests and projections."""
        if self._is_key_rejected:
            raise AuthError(AUTH_REJECTED)
        return self.get_snapshots(sources)

    def get_fresh_sources(self, sources: Iterable[str]) -> tuple[str, ...]:
        """Find complete cached snapshots a starting scope can publish immediately."""
        if self._is_key_rejected:
            raise AuthError(AUTH_REJECTED)
        now = asyncio.get_running_loop().time()
        return tuple(
            name
            for name in sources
            if (slot := self._slots[name]).snapshot.is_available and slot.due_at > now
        )

    def health(self, sources: Iterable[str]) -> dict[str, dict[str, object]]:
        """Summarize only requested feeds. Never include keys, addresses or provider text."""
        now, clock = asyncio.get_running_loop().time(), datetime.now(UTC)
        result = {}
        for name in sources:
            slot = self._slots[name]
            snapshot = slot.snapshot
            if self._is_key_rejected:
                status = "rejected"
            elif now < self._budget.pause_until:
                status = "paused"
            elif slot.lock.locked():
                status = "refreshing"
            elif snapshot.is_available:
                status = "ready"
            elif snapshot.error == INCOMPLETE_FEED:
                status = "incomplete"
            else:
                status = "unavailable" if snapshot.error else "pending"
            stamp = snapshot.last_success
            result[name] = {
                "status": status,
                "due_in_s": max(
                    0, round(max(slot.due_at, self._budget.pause_until, self._budget.next_start) - now)
                ),
                "http_starts": slot.requests_started,
                "cache_hits": slot.cache_hits,
                "last_success": stamp.isoformat() if stamp else None,
                "age_s": max(0, int((clock - stamp).total_seconds())) if stamp else None,
            }
        return result

    def diagnostics(self, sources: Iterable[str]) -> dict[str, object]:
        """Return timing and retry counts without exposing identity or request data."""
        now = asyncio.get_running_loop().time()
        return {
            "waiting_requests": self._budget.waiting,
            "provider_pause_remaining_s": max(0, round(self._budget.pause_until - now, 1)),
            "is_key_rejected": self._is_key_rejected,
            "sources": {
                name: {
                    "attempts_failed": slot.attempts_failed,
                    "due_in_s": max(0, round(slot.due_at - now, 1)),
                    "http_starts": slot.requests_started,
                    "cache_hits": slot.cache_hits,
                    "last_body_bytes": slot.response_bytes,
                    "last_download_ms": slot.response_ms,
                }
                for name in sources
                if (slot := self._slots.get(name)) is not None
            },
        }

    async def async_validate(self) -> None:
        """Check one documented feed under the same quota as regular updates."""
        started = asyncio.get_running_loop().time()
        if self._key_confirmed_at is not None and started - self._key_confirmed_at < KEY_TRUST_SECONDS:
            return
        snapshot = await self._async_get_feed(VALIDATION_FEED, started, is_forced=True, is_key_check=True)
        if self._key_confirmed_at is None or started - self._key_confirmed_at >= KEY_TRUST_SECONDS:
            raise FeedError(snapshot.error or "UDOT did not return an available feed")

    async def async_refresh(
        self,
        sources: Iterable[str],
        *,
        force: bool = False,
        departure: bool = False,
        publish: Callable[[dict[str, FeedSnapshot]], Awaitable[None]] | None = None,
    ) -> dict[str, FeedSnapshot]:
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

        if departure:
            # Sort before starting tasks so the first free slot also honors the priority.
            names = tuple(sorted(names, key=lambda source: _DEPARTURE_PRIORITY.get(source, 60)))
        started = asyncio.get_running_loop().time()
        try:
            async with asyncio.TaskGroup() as batch:
                pending = {
                    name: batch.create_task(
                        self._async_get_feed(name, started, is_forced=force, departure=departure)
                    )
                    for name in names
                }
                if publish is not None:
                    # A slow sibling cannot hold back a verified feed. Leave the
                    # final batch to Home Assistant's normal coordinator commit.
                    remaining = set(pending.values())
                    while len(remaining) > 1:
                        done, remaining = await asyncio.wait(remaining, return_when=asyncio.FIRST_COMPLETED)
                        if remaining:
                            await publish(
                                self.publishable_snapshots(k for k, task in pending.items() if task in done)
                            )
        except* AuthError:
            raise AuthError(AUTH_REJECTED) from None
        # A second scope can finish a newer poll while we await a slower sibling.
        return self.publishable_snapshots(names)

    async def _async_get_feed(
        self,
        name: str,
        started: float,
        *,
        is_forced: bool,
        is_key_check: bool = False,
        departure: bool = False,
    ) -> FeedSnapshot:
        """Acquire a per-feed slot and replace its snapshot only after validation."""
        loop = asyncio.get_running_loop()
        slot = self._slots[name]
        async with slot.lock:
            if self._is_key_rejected and not is_key_check:
                raise AuthError(AUTH_REJECTED)
            now = loop.time()
            if slot.completed_at >= started or (
                not is_key_check
                and now < slot.due_at
                and (not is_forced or now - slot.completed_at < MIN_FORCED_AGE_SECONDS)
            ):
                slot.cache_hits = min(_COUNTER_LIMIT, slot.cache_hits + 1)
                return slot.snapshot
            try:
                parsed = await self._async_read(name, is_key_check=is_key_check, departure=departure)
                records = await asyncio.to_thread(slot.merged, parsed)
            except AuthError:
                self._reject_key()
                raise
            except _ProviderPause:
                slot.defer(loop.time(), self._budget.pause_until)
            except _RateResponse as err:
                slot.failed(err, loop.time(), self._budget.pause_until)
            except FeedError as err:
                slot.failed(err, loop.time())
            else:
                if self._is_key_rejected and not is_key_check:
                    raise AuthError(AUTH_REJECTED)
                self._is_key_rejected = False
                self._key_confirmed_at = loop.time()
                slot.publish(parsed, records, self._key_confirmed_at, FEEDS[name].interval)
            return slot.snapshot

    def _reject_key(self) -> None:
        """Make every shared feed unavailable without discarding its last data."""
        # No await here: other workers recheck the credential before publishing success.
        self._is_key_rejected = True
        self._key_confirmed_at = None
        for slot in self._slots.values():
            slot.snapshot = replace(slot.snapshot, is_available=False, error=AUTH_REJECTED)
            slot.due_at = -1.0

    async def _async_read(self, name: str, *, is_key_check: bool, departure: bool = False) -> ParsedFeed:
        """Retry transient HTTP failures and remember any pause immediately."""
        priority = min(60, FEEDS[name].interval // 10)
        if departure:
            priority = _DEPARTURE_PRIORITY.get(name, priority)
        slot = self._slots[name]
        loop = asyncio.get_running_loop()
        for attempt in range(MAX_ATTEMPTS):
            try:
                await self._budget.async_reserve(is_key_check=is_key_check, owner=self, priority=priority)
                if self._is_key_rejected and not is_key_check:
                    raise AuthError(AUTH_REJECTED)
                started = loop.time()
                slot.requests_started = min(_COUNTER_LIMIT, slot.requests_started + 1)
                body, retry_after = await self._async_request(name)
                slot.response_ms = round((loop.time() - started) * 1000)
                slot.response_bytes = len(body)
                return await asyncio.to_thread(_parse_feed, name, body, retry_after)
            except _ProviderPause:
                if attempt:
                    # A prior attempt in this poll did fail before the shared pause began.
                    raise _RateResponse(delay=0) from None
                raise
            except _RateResponse as err:
                if err.delay:
                    self._budget.pause(err.delay)
                raise
            except (aiohttp.ClientError, TimeoutError, OSError, _Retryable) as err:
                _LOGGER.debug("UDOT %s request attempt %d failed (%s)", name, attempt + 1, type(err).__name__)
        raise FeedError("UDOT could not complete the metadata request") from None

    async def _async_request(self, name: str) -> tuple[bytearray, str | None]:
        """Return the bounded body and retry hint, even when HTTP 200 carries a throttle."""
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
            retry_after = response.headers.get("Retry-After")
            if status == HTTPStatus.TOO_MANY_REQUESTS or (
                status == HTTPStatus.SERVICE_UNAVAILABLE and retry_after is not None
            ):
                raise _RateResponse(_retry_after(retry_after))
            if status == HTTPStatus.REQUEST_TIMEOUT or status >= HTTPStatus.INTERNAL_SERVER_ERROR:
                raise _Retryable("UDOT could not process the metadata request")
            # UDOT can reject a developer key with an XML error despite the JSON request.
            if (
                status == HTTPStatus.BAD_REQUEST
                and (error_body := await _async_bounded_body(response, MAX_ERROR_BYTES)) is not None
            ):
                _raise_provider_error(_read_error_body(error_body), retry_after)
            if status != HTTPStatus.OK:
                raise FeedError(f"UDOT metadata returned HTTP {status}")
            if (body := await _async_bounded_body(response, MAX_RESPONSE_BYTES)) is None:
                raise FeedError("UDOT metadata exceeded the response size limit")
            return body, retry_after
