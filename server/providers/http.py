"""Shared HTTP behaviour: one attempt, with failures sorted by what to do next."""

import asyncio
import logging

import httpx

from server.errors import ProviderError

log = logging.getLogger("margaret")

RETRY_PAUSE_S = 0.25
_TEMPORARY = {408, 429, 500, 502, 503, 504}


class Temporary(ProviderError):
    """Worth one more try."""


class Rejected(ProviderError):
    """The provider refused the request, so sending it again will not help."""

    def __init__(self, provider_status: int):
        super().__init__()
        self.provider_status = provider_status


def client(timeout_s: float, transport: httpx.AsyncBaseTransport | None = None):
    return httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_s, connect=min(3.0, timeout_s)),
        # Must outlast the gap between turns, while Margaret speaks and the student
        # thinks and replies.
        limits=httpx.Limits(keepalive_expiry=120),
        transport=transport,
    )


async def post(http: httpx.AsyncClient, name: str, url: str, **request) -> httpx.Response:
    """Send once. Logs status codes only: bodies can echo what a student said."""
    try:
        response = await http.post(url, **request)
    except httpx.TransportError as error:
        log.warning("%s unreachable reason=%s", name, type(error).__name__)
        raise Temporary() from None
    if response.is_success:
        return response
    log.warning("%s returned status=%d", name, response.status_code)
    if response.status_code in _TEMPORARY:
        raise Temporary()
    raise Rejected(response.status_code)


async def post_with_retry(http: httpx.AsyncClient, name: str, url: str, **request):
    try:
        return await post(http, name, url, **request)
    except Temporary:
        await asyncio.sleep(RETRY_PAUSE_S)
        return await post(http, name, url, **request)
