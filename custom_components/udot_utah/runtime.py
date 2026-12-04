# Copyright 2026 - Foobucket
"""Share one rate budget per credential across setup flows and monitored areas."""

from asyncio import TimerHandle
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .definitions import DOMAIN
from .gateway import TrafficGateway

# A remove/re-add or a config flow must not reset UDOT's rolling 60-second budget.
IDLE_SECONDS = 120


@dataclass(slots=True)
class _PoolEntry:
    gateway: TrafficGateway
    users: int = 0
    expiry: TimerHandle | None = None


@dataclass(slots=True)
class GatewayLease:
    """An individual owner's claim on a shared transport."""

    gateway: TrafficGateway
    release: Callable[[], None]


@callback
def acquire_gateway(hass: HomeAssistant, api_key: str) -> GatewayLease:
    """Acquire on the event loop. The last release schedules credential eviction."""
    pool: dict[bytes, _PoolEntry] = hass.data.setdefault(DOMAIN, {})
    identity = sha256(api_key.encode()).digest()
    if (item := pool.get(identity)) is None:
        item = pool[identity] = _PoolEntry(TrafficGateway(async_get_clientsession(hass), api_key))
    if item.expiry is not None:
        item.expiry.cancel()
        item.expiry = None
    item.users += 1
    released = False

    @callback
    def release() -> None:
        nonlocal released
        if released:
            return
        released = True
        item.users -= 1
        if item.users == 0:
            # Reacquiring this key cancels the callback before using its cache.
            item.expiry = hass.loop.call_later(IDLE_SECONDS, pool.pop, identity, None)

    return GatewayLease(item.gateway, release)
