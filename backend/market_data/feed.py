"""Market data interfaces and a simulated feed for paper trading and development.

The simulated feed produces a seeded random walk. Its prices are NOT real market prices.
"""

import random
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Protocol

from backend.core.database import utcnow


@dataclass(frozen=True)
class Quote:
    symbol: str
    last: Decimal
    bid: Decimal
    ask: Decimal
    timestamp: datetime
    simulated: bool = False

    def age_seconds(self, now: datetime | None = None) -> float:
        return ((now or utcnow()) - self.timestamp).total_seconds()


@dataclass(frozen=True)
class Candle:
    symbol: str
    start: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


class MarketDataProvider(Protocol):
    def get_quote(self, symbol: str) -> Quote | None: ...

    def get_candles(
        self, symbol: str, interval_seconds: int, limit: int
    ) -> list[Candle]: ...


def _round_tick(value: Decimal, tick: Decimal) -> Decimal:
    return ((value / tick).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * tick).quantize(tick)


class SimulatedFeed:
    """Thread-safe random-walk quote source with on-demand synthetic candle history."""

    def __init__(
        self,
        base_prices: dict[str, Decimal],
        *,
        seed: int = 7,
        tick_size: Decimal = Decimal("0.05"),
        volatility: float = 0.0015,
        spread_ticks: int = 1,
    ) -> None:
        self._rng = random.Random(seed)
        self._tick = tick_size
        self._vol = volatility
        self._spread = tick_size * spread_ticks
        self._lock = threading.Lock()
        self._base = dict(base_prices)
        self._quotes: dict[str, Quote] = {}
        now = utcnow()
        for symbol, price in base_prices.items():
            self._quotes[symbol] = self._make(symbol, price, now)

    def _make(self, symbol: str, last: Decimal, ts: datetime) -> Quote:
        last = _round_tick(last, self._tick)
        return Quote(symbol, last, last - self._spread, last + self._spread, ts, simulated=True)

    @property
    def symbols(self) -> list[str]:
        return sorted(self._quotes)

    def get_quote(self, symbol: str) -> Quote | None:
        with self._lock:
            return self._quotes.get(symbol)

    def set_price(self, symbol: str, price: Decimal, at: datetime | None = None) -> Quote:
        """Deterministic override, used by tests and market replay."""
        with self._lock:
            quote = self._make(symbol, price, at or utcnow())
            self._quotes[symbol] = quote
            return quote

    def tick(self) -> list[Quote]:
        now = utcnow()
        with self._lock:
            updated = []
            for symbol, quote in self._quotes.items():
                step = Decimal(str(self._rng.gauss(0, self._vol)))
                price = max(quote.last * (1 + step), self._tick)
                self._quotes[symbol] = self._make(symbol, price, now)
                updated.append(self._quotes[symbol])
            return updated

    def get_candles(self, symbol: str, interval_seconds: int = 60, limit: int = 200) -> list[Candle]:
        """Synthetic history ending at the current price; deterministic per symbol+interval."""
        quote = self.get_quote(symbol)
        if quote is None:
            return []
        rng = random.Random(f"{symbol}:{interval_seconds}")
        vol = self._vol * (interval_seconds / 60) ** 0.5 * 4
        closes = [float(quote.last)]
        for _ in range(limit - 1):
            closes.append(closes[-1] / (1 + rng.gauss(0, vol)))
        closes.reverse()
        end = quote.timestamp.replace(microsecond=0)
        end -= timedelta(seconds=end.timestamp() % interval_seconds)
        candles = []
        prev_close = closes[0]
        for i, close in enumerate(closes):
            open_ = prev_close
            wiggle = abs(rng.gauss(0, vol)) * close
            high, low = max(open_, close) + wiggle, min(open_, close) - wiggle
            candles.append(
                Candle(
                    symbol=symbol,
                    start=end - timedelta(seconds=interval_seconds * (limit - 1 - i)),
                    open=_round_tick(Decimal(str(open_)), self._tick),
                    high=_round_tick(Decimal(str(high)), self._tick),
                    low=_round_tick(Decimal(str(max(low, float(self._tick)))), self._tick),
                    close=_round_tick(Decimal(str(close)), self._tick),
                    volume=Decimal(rng.randint(1_000, 50_000)),
                )
            )
            prev_close = close
        return candles


# Illustrative NSE universe for the paper market. Starting prices are arbitrary, not market data.
DEMO_INSTRUMENTS: list[tuple[str, str, str, Decimal]] = [
    ("RELIANCE", "Reliance Industries", "Energy", Decimal("1300")),
    ("TCS", "Tata Consultancy Services", "Technology", Decimal("3500")),
    ("INFY", "Infosys", "Technology", Decimal("1600")),
    ("HDFCBANK", "HDFC Bank", "Financial Services", Decimal("1700")),
    ("ICICIBANK", "ICICI Bank", "Financial Services", Decimal("1250")),
    ("ITC", "ITC", "Consumer Goods", Decimal("420")),
    ("HINDUNILVR", "Hindustan Unilever", "Consumer Goods", Decimal("2400")),
    ("SBIN", "State Bank of India", "Financial Services", Decimal("800")),
    ("BHARTIARTL", "Bharti Airtel", "Telecom", Decimal("1600")),
    ("TATAMOTORS", "Tata Motors", "Automobile", Decimal("700")),
]
