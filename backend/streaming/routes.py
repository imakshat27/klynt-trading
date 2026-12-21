"""The /api/v1/stream WebSocket.

Protocol (JSON text frames):

  browser -> server   {"op": "subscribe", "symbols": ["RELIANCE", "TCS"]}
                      Replaces the set of symbols to receive. Sent again whenever it changes.

  server -> browser   {"type": "hello"}                       connection is authenticated
                      {"type": "quotes", "quotes": [...]}     newest quote per symbol
                      {"type": "events", "events": [...]}     trading events for this workspace

Close codes: 4401 not signed in (or the session expired), 4400 a malformed message.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from urllib.parse import urlsplit

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from backend.api.deps import SESSION_COOKIE, Principal, principal_for_token
from backend.api.schemas import QuoteOut
from backend.core.config import settings
from backend.core.runtime import Runtime
from backend.execution.service import default_connection
from backend.streaming.hub import MAX_SYMBOLS, PAPER, Subscriber

logger = logging.getLogger(__name__)
router = APIRouter()

REVALIDATE_SECONDS = 60
CLOSE_UNAUTHORIZED = 4401
CLOSE_BAD_MESSAGE = 4400


def quote_payload(quote) -> dict:
    return QuoteOut.model_validate(quote, from_attributes=True).model_dump(mode="json")


def _origin_allowed(ws: WebSocket) -> bool:
    """Browsers send cookies with WebSocket handshakes but don't apply CORS to them, so a
    hostile page could otherwise open a stream as you (cross-site WebSocket hijacking). Only
    pages served from Klynt's own host, or an origin listed in settings, may connect."""
    origin = ws.headers.get("origin")
    if origin is None:
        return True  # not a browser (curl, a script): it has to present the cookie itself
    if origin in settings.stream_allowed_origins:
        return True
    # Behind a proxy (Caddy in production, the Next.js dev server locally) the page's host
    # arrives as X-Forwarded-Host. Trusting it is safe for this check: the attack it stops
    # runs in a victim's browser, and a web page cannot set that header.
    hosts = {ws.headers.get("host"), ws.headers.get("x-forwarded-host")}
    return urlsplit(origin).netloc in hosts


def _authenticate(runtime: Runtime, token: str | None) -> Principal | None:
    session = runtime.session_factory()
    try:
        return principal_for_token(session, token)
    finally:
        session.close()


def price_source(runtime: Runtime, workspace_id: str) -> str:
    """Which prices a workspace's browsers follow: the simulation, or its FYERS connection."""
    session = runtime.session_factory()
    try:
        conn = default_connection(session, workspace_id)
        return PAPER if runtime.market_for(conn).simulated else conn.id
    finally:
        session.close()


def _snapshot(runtime: Runtime, source: str, symbols: set[str]) -> tuple[set[str], list[dict]]:
    """Keep the symbols this source can price, and their current quotes. Runs in a thread:
    for live prices it may call FYERS."""
    market = runtime.feed if source == PAPER else runtime.live_market(source)
    if market is None:
        return set(), []
    known = {s for s in symbols if market.knows(s)}
    if hasattr(market, "get_quotes"):
        quotes = market.get_quotes(sorted(known))
    else:
        quotes = [market.get_quote(s) for s in known]
    return known, [quote_payload(q) for q in quotes if q is not None]


@router.websocket("/api/v1/stream")
async def stream(ws: WebSocket) -> None:
    runtime: Runtime = ws.app.state.runtime
    if not _origin_allowed(ws):
        await ws.close(code=1008)  # policy violation; the handshake is refused
        return

    token = ws.cookies.get(SESSION_COOKIE)
    await ws.accept()
    principal = await asyncio.to_thread(_authenticate, runtime, token)
    if principal is None:
        # Accept-then-close so the browser sees *why* (4401) and stops retrying.
        await ws.close(code=CLOSE_UNAUTHORIZED, reason="Not signed in")
        return

    sub = Subscriber(principal.workspace_id, source=await asyncio.to_thread(price_source, runtime, principal.workspace_id))
    runtime.hub.add(sub)
    await ws.send_json({"type": "hello"})
    tasks = [
        asyncio.create_task(_receive(ws, runtime, sub)),
        asyncio.create_task(_send(ws, sub)),
        asyncio.create_task(_revalidate(ws, runtime, token)),
    ]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            if not t.cancelled() and t.exception() and not isinstance(t.exception(), WebSocketDisconnect):
                logger.warning("Stream closed after an error: %r", t.exception())
    finally:
        for t in tasks:
            t.cancel()
        runtime.hub.remove(sub)
        with contextlib.suppress(Exception):
            await ws.close()


async def _receive(ws: WebSocket, runtime: Runtime, sub: Subscriber) -> None:
    while True:
        raw = await ws.receive_text()
        try:
            msg = json.loads(raw)
            if msg.get("op") != "subscribe" or not isinstance(msg.get("symbols"), list):
                raise ValueError
            asked = {str(s).upper() for s in msg["symbols"][:MAX_SYMBOLS]}
        except (ValueError, AttributeError, TypeError):
            await ws.close(code=CLOSE_BAD_MESSAGE, reason="Expected {op: subscribe, symbols: [...]}")
            return
        added = asked - sub.symbols
        # Send the current price of new symbols straight away, so a row doesn't wait for a tick.
        wanted, snapshot = await asyncio.to_thread(_snapshot, runtime, sub.source, added)
        sub.symbols = (sub.symbols & asked) | wanted
        for q in snapshot:
            sub.offer_quote(q)


async def _send(ws: WebSocket, sub: Subscriber) -> None:
    while True:
        await sub.wake.wait()
        quotes, events = sub.drain()
        if events:
            await ws.send_json({"type": "events", "events": events})
        if quotes:
            await ws.send_json({"type": "quotes", "quotes": quotes})


async def _revalidate(ws: WebSocket, runtime: Runtime, token: str | None) -> None:
    """A WebSocket can stay open for days; logging out or session expiry must still end it."""
    while True:
        await asyncio.sleep(REVALIDATE_SECONDS)
        if await asyncio.to_thread(_authenticate, runtime, token) is None:
            await ws.close(code=CLOSE_UNAUTHORIZED, reason="Session ended")
            return
