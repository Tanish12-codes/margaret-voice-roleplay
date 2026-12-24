"""Simple limits, in memory, so that one visitor cannot use up the service.

They suit the single process this app runs in. They are not a defence against an
attack from many addresses: provider spending limits are.
"""

import hmac
import ipaddress
import logging
import time
from collections import deque
from collections.abc import Callable

from fastapi import Request

from server.config import Settings
from server.errors import AccessCodeNeeded, RateLimited

log = logging.getLogger("margaret")


class RateLimit:
    """At most `most` events per address in any `window_s` seconds. 0 means no limit."""

    def __init__(self, most: int, window_s: float, clock: Callable[[], float] = time.monotonic):
        self._most, self._window_s, self._clock = most, window_s, clock
        self._seen: dict[str, deque[float]] = {}

    def __len__(self) -> int:
        return len(self._seen)

    def allow(self, address: str) -> bool:
        if not self._most:
            return True
        now = self._clock()
        oldest = now - self._window_s
        for key in [k for k, times in self._seen.items() if times[-1] <= oldest]:
            del self._seen[key]
        times = self._seen.setdefault(address, deque())
        while times and times[0] <= oldest:
            times.popleft()
        if len(times) >= self._most:
            return False
        times.append(now)
        return True


def client_address(peer: str, forwarded: str, hops: int) -> str:
    """Who is calling, given `hops` proxies of our own in front.

    Each proxy adds the address it saw to the end of X-Forwarded-For. Anything
    before that was sent by the caller and could be made up.
    """
    chain = [part.strip() for part in forwarded.split(",") if part.strip()]
    if hops and len(chain) >= hops:
        return _network(chain[-hops]) or _network(peer) or peer
    return _network(peer) or peer


def _network(address: str) -> str | None:
    if address.count(":") == 1:
        address = address.split(":")[0]  # Some proxies add the port.
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return None
    if ip.version == 4:
        return str(ip)
    # One home or phone has a whole /64 of these to choose from.
    return str(ipaddress.ip_network((ip, 64), strict=False).network_address)


class Gate:
    """Checks a request before it can cost anything."""

    def __init__(self, settings: Settings):
        self._sessions = RateLimit(settings.sessions_per_ip_per_hour, 3600)
        self._turns = RateLimit(settings.turns_per_ip_per_minute, 60)
        self._hops = settings.proxy_hops
        self._code = settings.access_code.get_secret_value()
        self._warned = False

    def new_session(self, request: Request) -> None:
        # Counted first, so that the code cannot be guessed at speed.
        if not self._sessions.allow(self._address(request)):
            raise RateLimited("Too many sessions have been started from here. Try again later.")
        given = request.headers.get("x-access-code", "")
        if self._code and not hmac.compare_digest(given.encode(), self._code.encode()):
            raise AccessCodeNeeded()

    def new_turn(self, request: Request) -> None:
        if not self._turns.allow(self._address(request)):
            raise RateLimited()

    def _address(self, request: Request) -> str:
        forwarded = ",".join(request.headers.getlist("x-forwarded-for"))
        if forwarded and not self._hops and not self._warned:
            self._warned = True
            log.warning(
                "requests come through a proxy, so visitors may share one limit. Set PROXY_HOPS"
            )
        peer = request.client.host if request.client else "unknown"
        return client_address(peer, forwarded, self._hops)
