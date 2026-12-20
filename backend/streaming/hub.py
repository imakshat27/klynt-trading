"""Fan-out of live quotes and trading events to connected browsers.

The market loop runs in a worker thread; WebSocket connections live on the asyncio event
loop. The hub is the bridge: the loop calls `publish_*` from its thread, and the hub hands
the data to the event loop with `call_soon_threadsafe`, the one safe way to cross over.

Each connection gets a `Subscriber` that *coalesces* quotes: it keeps only the newest quote
per symbol until the connection gets round to sending. A slow phone on mobile data then
receives fewer, fresher updates instead of an ever-growing backlog of stale prices, and can
never slow down the market loop or anyone else. Events (an order filled, the emergency stop)
are never coalesced; they queue in order, up to a cap.

Today everything runs in one API process, so an in-memory hub is enough. When market data
moves to its own process (a live broker feed), the publish side swaps for Redis pub/sub and
this interface stays the same.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

MAX_SYMBOLS = 200
MAX_PENDING_EVENTS = 200


@dataclass(eq=False)
class Subscriber:
    workspace_id: str
    symbols: set[str] = field(default_factory=set)
    quotes: dict[str, dict] = field(default_factory=dict)
    events: deque[dict] = field(default_factory=lambda: deque(maxlen=MAX_PENDING_EVENTS))
    wake: asyncio.Event = field(default_factory=asyncio.Event)

    def offer_quote(self, quote: dict) -> None:
        if quote["symbol"] in self.symbols:
            self.quotes[quote["symbol"]] = quote  # newer replaces older: latest wins
            self.wake.set()

    def offer_event(self, event: dict) -> None:
        if event.get("workspace_id") == self.workspace_id:  # never leak another workspace's events
            self.events.append(event)
            self.wake.set()

    def drain(self) -> tuple[list[dict], list[dict]]:
        quotes, events = list(self.quotes.values()), list(self.events)
        self.quotes.clear()
        self.events.clear()
        self.wake.clear()
        return quotes, events


class StreamHub:
    def __init__(self) -> None:
        self._subscribers: set[Subscriber] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind(self, loop: asyncio.AbstractEventLoop) -> None:
        """Called once at startup with the event loop the WebSockets run on."""
        self._loop = loop

    @property
    def connections(self) -> int:
        return len(self._subscribers)

    def add(self, sub: Subscriber) -> None:
        self._subscribers.add(sub)

    def remove(self, sub: Subscriber) -> None:
        self._subscribers.discard(sub)

    # --- called from the market loop's thread -------------------------------------------

    def publish_quotes(self, quotes: list[dict]) -> None:
        self._call(self._fan_quotes, quotes)

    def publish_event(self, event: dict) -> None:
        self._call(self._fan_event, event)

    def _call(self, fn, arg) -> None:
        if self._loop is None or self._loop.is_closed() or not self._subscribers:
            return
        try:
            self._loop.call_soon_threadsafe(fn, arg)
        except RuntimeError:  # loop shutting down
            logger.debug("Stream hub loop closed; dropping publish")

    # --- run on the event loop --------------------------------------------------------

    def _fan_quotes(self, quotes: list[dict]) -> None:
        for sub in list(self._subscribers):
            for q in quotes:
                sub.offer_quote(q)

    def _fan_event(self, event: dict) -> None:
        for sub in list(self._subscribers):
            sub.offer_event(event)
