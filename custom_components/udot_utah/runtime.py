# Copyright 2026 - Foobucket
"""Share one metadata request budget and a separate cache for each credential."""

from asyncio import TimerHandle
from collections.abc import Callable
from dataclasses import dataclass, field
from hashlib import sha256

import aiohttp
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.util.hass_dict import HassKey

from .gateway import RequestBudget, TrafficGateway

# Keep recently used records across config flow, entry setup, and short reloads.
IDLE_SECONDS = 120


@dataclass(slots=True)
class _PoolEntry:
    """A key's cache can be evicted when its last consumer goes away."""

    gateway: TrafficGateway
    users: int = 0
    expiry: TimerHandle | None = None


@dataclass(slots=True)
class _Pool:
    """The transport and pacing clock have the lifetime of the HA instance."""

    session: aiohttp.ClientSession
    budget: RequestBudget = field(default_factory=RequestBudget)
    entries: dict[bytes, _PoolEntry] = field(default_factory=dict)
    stopped: bool = False


_POOL = HassKey[_Pool]("udot_utah.gateway_pool")


@dataclass(slots=True)
class GatewayLease:
    """An individual owner's claim on a shared transport."""

    gateway: TrafficGateway
    release: Callable[[], None]


@callback
def acquire_gateway(hass: HomeAssistant, api_key: str) -> GatewayLease:
    """Acquire on the event loop. The last release schedules credential eviction."""
    if (pool := hass.data.get(_POOL)) is None:
        # A setup flow can finish before the scopes that use this session. Manage
        # its lifetime here and leave the underlying connector to Home Assistant.
        pool = hass.data[_POOL] = _Pool(
            async_create_clientsession(
                hass, auto_cleanup=False, cookie_jar=aiohttp.DummyCookieJar(), trust_env=False
            )
        )

        @callback
        def stop(_event: Event) -> None:
            """Cancel delayed evictions and release the instance-owned session."""
            pool.stopped = True
            for pooled in pool.entries.values():
                if pooled.expiry is not None:
                    pooled.expiry.cancel()
            pool.entries.clear()
            pool.session.detach()

        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop)

    key = api_key.strip()
    identity = sha256(key.encode()).digest()
    if (item := pool.entries.get(identity)) is None:
        item = pool.entries[identity] = _PoolEntry(TrafficGateway(pool.session, key, pool.budget))
    if item.expiry is not None:
        item.expiry.cancel()
        item.expiry = None
    item.users += 1
    released = False

    @callback
    def release() -> None:
        """Release once, including when a failed setup unwinds."""
        nonlocal released
        if released:
            return
        released = True
        item.users -= 1
        if item.users == 0 and not pool.stopped:
            item.expiry = hass.loop.call_later(IDLE_SECONDS, pool.entries.pop, identity, None)

    return GatewayLease(item.gateway, release)
