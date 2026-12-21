"""Market data interfaces and a simulated feed for paper trading and development.

The simulated feed produces a seeded random walk. Its prices are NOT real market prices.
"""

import bisect
import random
import threading
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta, timezone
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
    # Last price of the previous trading day (exchange-local), for "day change" displays.
    prev_close: Decimal | None = None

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


IST = timezone(timedelta(hours=5, minutes=30))
SUPPORTED_INTERVALS = (60, 300, 900, 3600)  # 1m, 5m, 15m, 1h
HISTORY_MINUTES = 5 * 24 * 60  # five days of one-minute bars per symbol


class SimulatedFeed:
    """Thread-safe random-walk quote source with a stable, growing candle history.

    At start-up each symbol gets a deterministic five-day history of one-minute bars ending at
    its starting price. Every tick then updates the current minute's bar (or opens a new one),
    so past candles never change, as with a real feed. Longer intervals are aggregated from
    the one-minute bars. History is stored as floats: it is display data, never used for
    order pricing (quotes stay Decimal).
    """

    def __init__(
        self,
        base_prices: dict[str, Decimal],
        *,
        seed: int = 7,
        tick_size: Decimal = Decimal("0.05"),
        volatility: float = 0.0001,
        spread_ticks: int = 1,
        history_minutes: int = HISTORY_MINUTES,
    ) -> None:
        self._rng = random.Random(seed)
        self._tick = tick_size
        self._vol = volatility
        self._spread = tick_size * spread_ticks
        self._lock = threading.Lock()
        self._quotes: dict[str, Quote] = {}
        # symbol -> list of [minute_start_epoch, open, high, low, close, volume]
        self._bars: dict[str, list[list[float]]] = {}
        now = utcnow()
        for symbol, price in base_prices.items():
            self._quotes[symbol] = self._make(symbol, price, now)
            self._bars[symbol] = self._seed_history(symbol, float(price), now, history_minutes, seed)

    def _make(self, symbol: str, last: Decimal, ts: datetime) -> Quote:
        last = _round_tick(last, self._tick)
        return Quote(symbol, last, last - self._spread, last + self._spread, ts, simulated=True)

    def _seed_history(
        self, symbol: str, last: float, now: datetime, minutes: int, seed: int
    ) -> list[list[float]]:
        rng = random.Random(f"{seed}:{symbol}")
        # Per-minute moves sized so a day's drift is a few percent, like a large-cap stock.
        vol = self._vol * 6
        closes = [last]
        for _ in range(minutes - 1):
            closes.append(closes[-1] / (1 + rng.gauss(0, vol)))
        closes.reverse()
        current_minute = int(now.timestamp()) // 60 * 60
        bars: list[list[float]] = []
        prev = closes[0]
        for i, close in enumerate(closes):
            start = current_minute - 60 * (minutes - 1 - i)
            wiggle = abs(rng.gauss(0, vol)) * close
            high, low = max(prev, close) + wiggle, max(min(prev, close) - wiggle, float(self._tick))
            bars.append([start, prev, high, low, close, float(rng.randint(200, 8000))])
            prev = close
        return bars

    def _record(self, symbol: str, price: float, ts: datetime, volume: float) -> None:
        bars = self._bars.setdefault(symbol, [])
        minute = int(ts.timestamp()) // 60 * 60
        if bars and bars[-1][0] == minute:
            bar = bars[-1]
            bar[2], bar[3], bar[4] = max(bar[2], price), min(bar[3], price), price
            bar[5] += volume
        elif not bars or minute > bars[-1][0]:
            open_ = bars[-1][4] if bars else price
            bars.append([minute, open_, max(open_, price), min(open_, price), price, volume])
        # A timestamp older than the newest bar (test overrides) leaves history untouched.

    @property
    def symbols(self) -> list[str]:
        return sorted(self._quotes)

    simulated = True  # a MarketData source whose prices are not real

    def knows(self, symbol: str) -> bool:
        return symbol.upper() in self._quotes

    def get_quote(self, symbol: str) -> Quote | None:
        with self._lock:
            quote = self._quotes.get(symbol)
            if quote is None:
                return None
            return replace(quote, prev_close=self._prev_close(symbol, quote.timestamp))

    def _prev_close(self, symbol: str, now: datetime) -> Decimal | None:
        """Close of the last one-minute bar before today's exchange-local midnight."""
        bars = self._bars.get(symbol)
        if not bars:
            return None
        local = now.astimezone(IST)
        midnight = int(local.replace(hour=0, minute=0, second=0, microsecond=0).timestamp())
        i = bisect.bisect_left(bars, midnight, key=lambda b: b[0])
        return _round_tick(Decimal(str(bars[i - 1][4])), self._tick) if i > 0 else None

    def set_price(self, symbol: str, price: Decimal, at: datetime | None = None) -> Quote:
        """Deterministic override, used by tests and market replay."""
        with self._lock:
            quote = self._make(symbol, price, at or utcnow())
            self._quotes[symbol] = quote
            self._record(symbol, float(quote.last), quote.timestamp, 0.0)
            return quote

    def tick(self) -> list[Quote]:
        now = utcnow()
        with self._lock:
            updated = []
            for symbol, quote in self._quotes.items():
                step = Decimal(str(self._rng.gauss(0, self._vol)))
                price = max(quote.last * (1 + step), self._tick)
                self._quotes[symbol] = self._make(symbol, price, now)
                self._record(symbol, float(self._quotes[symbol].last), now, float(self._rng.randint(5, 120)))
                updated.append(self._quotes[symbol])
            return updated

    def get_candles(self, symbol: str, interval_seconds: int = 60, limit: int = 200) -> list[Candle]:
        """The newest `limit` candles of `interval_seconds`, aggregated from one-minute bars."""
        if interval_seconds not in SUPPORTED_INTERVALS:
            raise ValueError(f"Unsupported interval {interval_seconds}; use one of {SUPPORTED_INTERVALS}")
        with self._lock:
            bars = self._bars.get(symbol)
            if not bars:
                return []
            per = interval_seconds // 60
            # Enough one-minute bars to fill `limit` buckets (plus one partial bucket).
            source = [list(b) for b in bars[-(limit + 1) * per:]]
        buckets: list[list[float]] = []
        for start, o, h, low, c, v in source:
            bucket = int(start) // interval_seconds * interval_seconds
            if buckets and buckets[-1][0] == bucket:
                b = buckets[-1]
                b[2], b[3], b[4], b[5] = max(b[2], h), min(b[3], low), c, b[5] + v
            else:
                buckets.append([bucket, o, h, low, c, v])
        d = lambda x: _round_tick(Decimal(str(x)), self._tick)  # noqa: E731
        return [
            Candle(symbol, datetime.fromtimestamp(b[0], UTC), d(b[1]), d(b[2]), d(b[3]), d(b[4]), Decimal(int(b[5])))
            for b in buckets[-limit:]
        ]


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
