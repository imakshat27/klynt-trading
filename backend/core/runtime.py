"""Process-wide services: DB sessions, market data and broker adapters.

The API builds one Runtime at startup; tests build their own with an isolated database.
"""

import threading
from collections.abc import Callable
from typing import Protocol

import httpx
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.brokers.base.adapter import BrokerAdapter
from backend.brokers.fyers.broker import FyersBroker
from backend.brokers.fyers.market import FyersMarket
from backend.brokers.paper.broker import PaperBroker
from backend.core.database import session_scope
from backend.core.domain import ExecutionMode
from backend.core.models import BrokerConnection
from backend.market_data.feed import DEMO_INSTRUMENTS, Candle, Quote, SimulatedFeed
from backend.market_data.history import HistoryImporter
from backend.strategies.runtime import StrategyRunner
from backend.streaming.hub import StreamHub


class MarketData(Protocol):
    """What the API needs from a price source. SimulatedFeed and FyersMarket both provide it."""

    simulated: bool

    def get_quote(self, symbol: str) -> Quote | None: ...

    def get_candles(self, symbol: str, interval_seconds: int, limit: int) -> list[Candle]: ...

    def knows(self, symbol: str) -> bool: ...


class Runtime:
    def __init__(self, session_factory: sessionmaker, feed: SimulatedFeed | None = None) -> None:
        self.session_factory = session_factory
        self.feed = feed or SimulatedFeed({sym: px for sym, _, _, px in DEMO_INSTRUMENTS})
        self._brokers: dict[str, BrokerAdapter] = {}
        self._lock = threading.Lock()
        self.loop_status = "not started"
        self.hub = StreamHub()  # live push to browsers; see backend/streaming
        self._markets: dict = {}  # live market data per FYERS connection
        # Set by the app at startup: pushes live quotes to the browsers following that connection.
        self.live_quote_sink: Callable[[str, list], None] = lambda source, quotes: None
        self.live_tracked_at: dict[str, float] = {}  # when each live connection's orders were last read
        self.start_live_polling = False  # the app turns this on; tests poll by hand
        # Outbound calls to brokers (FYERS). One pooled client; tests swap in a mock transport.
        self.http = httpx.Client(timeout=10, follow_redirects=False,
                                 limits=httpx.Limits(keepalive_expiry=5))  # don't reuse long-idle connections
        self._history = HistoryImporter(session_factory, self.http)
        self.strategies = StrategyRunner(session_factory)  # paper runs, moved on by each evening's prices

    @property
    def history(self) -> HistoryImporter:
        """Downloads NSE's daily prices for backtests (one import at a time)."""
        self._history.http = self.http  # tests swap in a mock transport after start-up
        return self._history

    def broker(self, connection: BrokerConnection) -> BrokerAdapter:
        with self._lock:
            adapter = self._brokers.get(connection.id)
            if adapter is None:
                if connection.broker == "paper":
                    adapter = PaperBroker(self.session_factory, self.feed, connection.id)
                elif connection.broker == "fyers":
                    adapter = FyersBroker(self.session_factory, self.http, connection.id,
                                          self._fyers_market(connection.id))
                else:
                    raise NotImplementedError(f"Broker '{connection.broker}' is not available yet")
                adapter.connect()
                self._brokers[connection.id] = adapter
            return adapter

    def _fyers_market(self, connection_id: str):
        market = self._markets.get(connection_id)
        if market is None:
            market = FyersMarket(
                self.session_factory, self.http, connection_id,
                subscribed=lambda: self.hub.symbols(connection_id),
                on_quotes=lambda quotes: self.live_quote_sink(connection_id, quotes),
            )
            self._markets[connection_id] = market
        if self.start_live_polling:
            market.start()
        return market

    def market_for(self, connection: BrokerConnection) -> MarketData:
        """Where prices come from for a connection: the simulation for paper, FYERS for live.
        FYERS' terms forbid its data in paper trading, so a paper connection never gets it."""
        if connection.mode == ExecutionMode.LIVE.value and connection.broker == "fyers":
            with self._lock:
                return self._fyers_market(connection.id)
        return self.feed

    def live_market(self, connection_id: str) -> FyersMarket | None:
        with self._lock:
            return self._markets.get(connection_id)

    def forget_broker(self, connection_id: str) -> None:
        """Drop a cached adapter, e.g. after its connection is removed."""
        with self._lock:
            adapter = self._brokers.pop(connection_id, None)
            market = self._markets.pop(connection_id, None)
        if adapter is not None:
            adapter.disconnect()
        if market is not None:
            market.stop()

    def paper_brokers(self) -> list[tuple[BrokerConnection, PaperBroker]]:
        with session_scope(self.session_factory) as s:
            conns = s.scalars(
                select(BrokerConnection).where(BrokerConnection.mode == ExecutionMode.PAPER.value)
            ).all()
        return [(c, self.broker(c)) for c in conns]  # type: ignore[misc]
