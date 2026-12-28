"""Protect a public installation: who may ask, how often, how much, and what leaks."""

import logging
import math
import time
import traceback
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from ipaddress import IPv6Address, IPv6Network, ip_address
from typing import Any

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

logger = logging.getLogger("kyoshift")

MAX_BODY = 16 * 1024  # The longest valid journey request is under 3 KB.
MAX_SENDERS = 10_000
SEARCH_PATH = "/v1/journeys"
DESCRIPTIONS = ("/docs", "/openapi.json")  # Counted, so that keys cannot be tried.
HEADERS = {
    "Cross-Origin-Resource-Policy": "same-origin",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


@dataclass(frozen=True)
class Rate:
    """How many requests may come at once, and how soon one more is allowed."""

    burst: int
    seconds: float


# One search on the page sends two requests: the journey, and going directly.
SEARCHES = Rate(burst=20, seconds=4)
LOOKUPS = Rate(burst=60, seconds=0.5)


class Allowance:
    """Count requests per sender, in memory only."""

    def __init__(
        self,
        burst: int,
        seconds: float,
        clock: Callable[[], float] = time.monotonic,
        senders: int = MAX_SENDERS,
    ) -> None:
        self._burst = burst
        self._seconds = seconds
        self._clock = clock
        self._senders = senders
        # When each sender's allowance is full again; the least recent sender first.
        self._full_at: OrderedDict[str, float] = OrderedDict()

    def __len__(self) -> int:
        return len(self._full_at)

    def wait(self, name: str) -> float:
        """Take one request, or say how many seconds until one is allowed."""
        now = self._clock()
        full_at = max(self._full_at.get(name, now), now) + self._seconds
        late = full_at - now - self._burst * self._seconds
        if late <= 0:
            self._full_at[name] = full_at
        if name in self._full_at:
            self._full_at.move_to_end(name)
        if len(self._full_at) > self._senders:
            self._full_at.popitem(last=False)
        return max(late, 0)


def sender(scope: Mapping[str, Any]) -> str:
    """Name who is asking. One IPv6 connection owns a whole /64 network."""
    host = str((scope.get("client") or ("",))[0])
    try:
        address = ip_address(host)
    except ValueError:
        return host
    if not isinstance(address, IPv6Address):
        return host
    if address.ipv4_mapped:
        return str(address.ipv4_mapped)
    return str(IPv6Network((int(address), 64), strict=False).network_address)


def from_other_site(headers: Headers) -> bool:
    """Browsers name the asking site themselves; pages cannot change these headers."""
    if headers.get("sec-fetch-site", "none") not in ("same-origin", "none"):
        return True
    origin = headers.get("origin")
    if origin is None:
        return False
    return origin.partition("://")[2].lower() != headers.get("host", "").lower()


class Guard:
    def __init__(self, app: ASGIApp, limited: bool = True) -> None:
        self.app = app
        self.searches = Allowance(SEARCHES.burst, SEARCHES.seconds) if limited else None
        self.lookups = Allowance(LOOKUPS.burst, LOOKUPS.seconds) if limited else None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path: str = scope["path"]
        is_data = path.startswith("/v1/") or path == "/site.json"
        started = False

        async def answer(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                headers.update(HEADERS)
                if is_data:
                    headers["Cache-Control"] = "no-store"
            await send(message)

        async def refuse(status: int, code: str, wait: float = 0) -> None:
            retry = {"Retry-After": str(math.ceil(wait))} if wait else None
            body = {"detail": {"code": code}}
            await JSONResponse(body, status, retry)(scope, receive, answer)

        if is_data and from_other_site(Headers(scope=scope)):
            return await refuse(403, "other_origin")
        if path.startswith("/v1/") or path in DESCRIPTIONS:
            allowance = self.searches if path == SEARCH_PATH else self.lookups
            wait = allowance.wait(sender(scope)) if allowance is not None else 0
            if wait:
                return await refuse(429, "rate_limited", wait)

        try:
            body = await read_body(receive)
        except ClientDisconnect:
            return
        if body is None:
            return await refuse(413, "request_too_large")
        waiting: list[Message] = [{"type": "http.request", "body": body}]

        async def replay() -> Message:
            return waiting.pop() if waiting else await receive()

        try:
            await self.app(scope, replay, answer)
        except Exception as error:
            # The message may quote what the traveller sent, so only the place is kept.
            where = "".join(traceback.format_tb(error.__traceback__))
            logger.error("%s\n%s", type(error).__name__, where)
            if not started:
                await refuse(500, "internal_error")


async def read_body(receive: Receive) -> bytes | None:
    """Return the whole body, or None as soon as it is too long."""
    body = bytearray()
    while True:
        message = await receive()
        if message["type"] != "http.request":
            raise ClientDisconnect
        body += message.get("body", b"")
        if len(body) > MAX_BODY:
            return None
        if not message.get("more_body", False):
            return bytes(body)
