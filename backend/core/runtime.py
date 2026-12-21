"""Process-wide services: DB sessions, market data and broker adapters.

The API builds one Runtime at startup; tests build their own with an isolated database.
"""

import threading

import httpx
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.brokers.base.adapter import BrokerAdapter
from backend.brokers.paper.broker import PaperBroker
from backend.core.database import session_scope
from backend.core.domain import ExecutionMode
from backend.core.models import BrokerConnection
from backend.market_data.feed import DEMO_INSTRUMENTS, SimulatedFeed
from backend.streaming.hub import StreamHub


class Runtime:
    def __init__(self, session_factory: sessionmaker, feed: SimulatedFeed | None = None) -> None:
        self.session_factory = session_factory
        self.feed = feed or SimulatedFeed({sym: px for sym, _, _, px in DEMO_INSTRUMENTS})
        self._brokers: dict[str, BrokerAdapter] = {}
        self._lock = threading.Lock()
        self.loop_status = "not started"
        self.hub = StreamHub()  # live push to browsers; see backend/streaming
        # Outbound calls to brokers (FYERS). One pooled client; tests swap in a mock transport.
        self.http = httpx.Client(timeout=10, follow_redirects=False,
                                 limits=httpx.Limits(keepalive_expiry=5))  # don't reuse long-idle connections

    def broker(self, connection: BrokerConnection) -> BrokerAdapter:
        with self._lock:
            adapter = self._brokers.get(connection.id)
            if adapter is None:
                if connection.broker != "paper":
                    # Live adapters (Zerodha, Dhan, ...) are added after API/regulatory review.
                    raise NotImplementedError(f"Broker '{connection.broker}' is not available yet")
                adapter = PaperBroker(self.session_factory, self.feed, connection.id)
                adapter.connect()
                self._brokers[connection.id] = adapter
            return adapter

    def paper_brokers(self) -> list[tuple[BrokerConnection, PaperBroker]]:
        with session_scope(self.session_factory) as s:
            conns = s.scalars(
                select(BrokerConnection).where(BrokerConnection.mode == ExecutionMode.PAPER.value)
            ).all()
        return [(c, self.broker(c)) for c in conns]  # type: ignore[misc]
