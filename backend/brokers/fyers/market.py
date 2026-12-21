"""Live prices and candles from FYERS, paced to last the whole trading day.

FYERS' free plan allows 5,000 market-data requests a day (and 5 a second, 50 a minute; going
over the per-minute limit more than three times blocks the account for the day). Polling once a
second would use the day's allowance by mid-morning. So this service:

- polls only the symbols someone is looking at (open streams, recent requests), 50 per request;
- spreads what's left of the day's allowance evenly over the time left in the session,
  never faster than every few seconds;
- keeps a reserve for charts, and caches candles for as long as a candle lasts;
- stores the day's usage in the database, so a redeploy doesn't reset the count.

Prices therefore update every few seconds rather than on every trade. Real-time streaming
through FYERS' data socket can replace the polling later without changing this interface.

FYERS' API terms (clause 11) forbid using this data for paper trading. Klynt uses it only for a
workspace in live mode, whose orders go to FYERS; paper mode keeps its simulated prices.
"""

from __future__ import annotations

import logging
import math
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import sessionmaker

from backend.brokers.fyers import service as fyers_service
from backend.brokers.fyers.client import (
    QUOTES_PER_REQUEST,
    FyersClient,
    FyersError,
    FyersSessionExpired,
)
from backend.brokers.fyers.instruments import fyers_symbol, klynt_symbol, known_symbols
from backend.core.database import session_scope, utcnow
from backend.core.models import BrokerApiUsage, BrokerConnection
from backend.market_data.feed import IST, Candle, Quote

logger = logging.getLogger(__name__)

DAILY_LIMIT = 5000
HARD_CAP = 4800  # never go past this, whatever the arithmetic says
CHART_RESERVE = 1200  # kept back from polling for candles and first-time quotes
MIN_POLL_SECONDS = 3.0
OFF_HOURS_POLL_SECONDS = 900.0  # prices barely move outside the session
WATCH_SECONDS = 180.0  # a symbol stays polled this long after the last request for it
SESSION_START, SESSION_END = (9, 0), (15, 30)  # IST, pre-open included

RESOLUTION = {60: "1", 300: "5", 900: "15", 3600: "60"}
LOOKBACK_DAYS = {60: 7, 300: 25, 900: 60, 3600: 99}  # FYERS allows up to 100 days a request


def trading_day(now: datetime) -> str:
    return now.astimezone(IST).date().isoformat()


def poll_interval(now: datetime, remaining: int, requests_per_poll: int) -> float | None:
    """Seconds until the next poll, or None when the day's polling allowance is spent."""
    local = now.astimezone(IST)
    start = local.replace(hour=SESSION_START[0], minute=SESSION_START[1], second=0, microsecond=0)
    end = local.replace(hour=SESSION_END[0], minute=SESSION_END[1], second=0, microsecond=0)
    usable = remaining - CHART_RESERVE
    if usable < requests_per_poll:
        return None
    if local.weekday() >= 5 or not start <= local < end:
        return OFF_HOURS_POLL_SECONDS
    polls_left = usable / max(requests_per_poll, 1)
    return max(MIN_POLL_SECONDS, (end - local).total_seconds() / polls_left)


class DataBudget:
    """Counts market-data requests per connection and trading day, persisted in the database."""

    def __init__(self, session_factory: sessionmaker, connection_id: str, clock: Callable[[], datetime] = utcnow):
        self.session_factory, self.connection_id, self.clock = session_factory, connection_id, clock
        self._day: str | None = None
        self._used = 0
        self._lock = threading.Lock()

    def _load(self, day: str) -> None:
        if self._day == day:
            return
        with session_scope(self.session_factory) as s:
            row = s.get(BrokerApiUsage, (self.connection_id, day, "data"))
            self._used = row.used if row else 0
        self._day = day

    def used(self) -> int:
        with self._lock:
            self._load(trading_day(self.clock()))
            return self._used

    def remaining(self) -> int:
        return HARD_CAP - self.used()

    def spend(self, n: int = 1, *, keep: int = 0) -> bool:
        """Take n requests from today's allowance, leaving at least `keep`. False if it can't."""
        with self._lock:
            day = trading_day(self.clock())
            self._load(day)
            if self._used + n > HARD_CAP - keep:
                return False
            self._used += n
            with session_scope(self.session_factory) as s:
                row = s.get(BrokerApiUsage, (self.connection_id, day, "data"))
                if row is None:
                    s.add(BrokerApiUsage(connection_id=self.connection_id, trading_date=day, bucket="data", used=n))
                else:
                    row.used += n
            return True


def to_quote(entry: dict, at: datetime) -> Quote | None:
    v = entry.get("v") or {}
    if entry.get("s") not in (None, "ok") or v.get("lp") in (None, 0):
        return None
    last = Decimal(str(v["lp"]))
    bid = Decimal(str(v.get("bid") or v["lp"]))
    ask = Decimal(str(v.get("ask") or v["lp"]))
    prev = v.get("prev_close_price")
    return Quote(symbol=klynt_symbol(entry.get("n") or v.get("symbol", "")), last=last, bid=bid, ask=ask,
                 timestamp=at, simulated=False, prev_close=Decimal(str(prev)) if prev else None)


def to_candle(symbol: str, row: list) -> Candle:
    epoch, o, h, low, c, vol = row[:6]
    return Candle(symbol=symbol, start=datetime.fromtimestamp(int(epoch), UTC), open=Decimal(str(o)),
                  high=Decimal(str(h)), low=Decimal(str(low)), close=Decimal(str(c)), volume=Decimal(str(vol or 0)))


class FyersMarket:
    """Market data for one FYERS connection. Thread-safe; polls on its own thread once started."""

    def __init__(self, session_factory: sessionmaker, http, connection_id: str, *,
                 subscribed: Callable[[], set[str]] = set, on_quotes: Callable[[list[Quote]], None] | None = None,
                 clock: Callable[[], datetime] = utcnow) -> None:
        self.session_factory, self.http, self.connection_id = session_factory, http, connection_id
        self.subscribed, self.on_quotes, self.clock = subscribed, on_quotes, clock
        self.budget = DataBudget(session_factory, connection_id, clock)
        self._quotes: dict[str, Quote] = {}
        self._watch: dict[str, float] = {}
        self._candles: dict[tuple[str, int], tuple[float, list[Candle]]] = {}
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._kick = threading.Event()
        self.last_poll_at: datetime | None = None
        self.next_poll_seconds: float | None = None
        self.problem: str | None = None  # why prices may be stale, in plain words

    # --- what the API and the stream call -------------------------------------------------

    @property
    def simulated(self) -> bool:
        return False

    def knows(self, symbol: str) -> bool:
        known = known_symbols()
        return not known or symbol.upper() in known  # before the master loads, let FYERS decide

    def watch(self, symbols) -> None:
        now = time.monotonic()
        with self._lock:
            for s in symbols:
                self._watch[s.upper()] = now

    def get_quote(self, symbol: str) -> Quote | None:
        return self.get_quotes([symbol])[0] if symbol else None

    def get_quotes(self, symbols: list[str]) -> list[Quote | None]:
        """Cached quotes; symbols never seen before are fetched once, straight away."""
        wanted = [s.upper() for s in symbols]
        self.watch(wanted)
        with self._lock:
            missing = [s for s in dict.fromkeys(wanted) if s not in self._quotes]
        if missing:
            self._fetch(missing, keep=0)
        with self._lock:
            return [self._quotes.get(s) for s in wanted]

    def fresh_quote(self, symbol: str, max_age: float = 5.0) -> Quote | None:
        """A quote fetched within the last few seconds, for checking an order. Costs one request
        from the allowance when the cached one is older."""
        symbol = symbol.upper()
        self.watch([symbol])
        with self._lock:
            cached = self._quotes.get(symbol)
        if cached is None or cached.age_seconds(self.clock()) > max_age:
            self._fetch([symbol], keep=0)
            with self._lock:
                cached = self._quotes.get(symbol)
        return cached

    def get_candles(self, symbol: str, interval_seconds: int, limit: int) -> list[Candle]:
        symbol = symbol.upper()
        key = (symbol, interval_seconds)
        ttl = max(60, interval_seconds)  # a candle can't change before the next one opens... much
        with self._lock:
            hit = self._candles.get(key)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1][-limit:]
        client = self._client()
        if client is None or interval_seconds not in RESOLUTION or not self.budget.spend(1):
            return hit[1][-limit:] if hit else []
        now = self.clock()
        start = now - timedelta(days=LOOKBACK_DAYS[interval_seconds])
        # Ending a minute ago returns only completed candles, as FYERS' docs advise.
        try:
            rows = client.history(fyers_symbol(symbol), RESOLUTION[interval_seconds],
                                  int(start.timestamp()), int(now.timestamp()) - 60)
        except FyersSessionExpired:
            self._expired()
            return hit[1][-limit:] if hit else []
        except FyersError as exc:
            logger.warning("FYERS history for %s failed: %s", symbol, exc)
            return hit[1][-limit:] if hit else []
        candles = [to_candle(symbol, r) for r in rows if len(r) >= 6]
        with self._lock:
            self._candles[key] = (time.monotonic(), candles)
        return candles[-limit:]

    def status(self) -> dict:
        return {
            "simulated": False,
            "source": "fyers",
            "last_poll_at": self.last_poll_at,
            "poll_seconds": self.next_poll_seconds,
            "requests_used_today": self.budget.used(),
            "daily_limit": DAILY_LIMIT,
            "problem": self.problem,
        }

    # --- polling -----------------------------------------------------------------------

    def start(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name=f"fyers-market-{self.connection_id}", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._kick.set()

    def _run(self) -> None:
        while not self._stop.is_set():
            wait = OFF_HOURS_POLL_SECONDS
            try:
                wait = self.poll_once()
            except Exception:  # keep polling; the next round may work
                logger.exception("FYERS polling failed")
                self.problem = "Klynt hit an unexpected error fetching prices"
                wait = 30.0
            self._kick.wait(timeout=wait)
            self._kick.clear()

    def watched(self) -> list[str]:
        cutoff = time.monotonic() - WATCH_SECONDS
        with self._lock:
            recent = {s for s, t in self._watch.items() if t >= cutoff}
            for s in [s for s, t in self._watch.items() if t < cutoff]:
                del self._watch[s]
        return sorted(recent | {s.upper() for s in self.subscribed()})

    def poll_once(self) -> float:
        """Fetch every watched symbol once if the budget allows. Returns seconds until the next poll."""
        symbols = self.watched()
        if not symbols:
            self.next_poll_seconds = None
            return 10.0  # nothing to do; look again soon in case someone starts watching
        per_poll = math.ceil(len(symbols) / QUOTES_PER_REQUEST)
        interval = poll_interval(self.clock(), self.budget.remaining(), per_poll)
        self.next_poll_seconds = interval
        if interval is None:
            self.problem = "Today's FYERS data allowance is nearly used up, so prices are paused until tomorrow"
            return OFF_HOURS_POLL_SECONDS
        self._fetch(symbols, keep=CHART_RESERVE)
        return interval

    def _fetch(self, symbols: list[str], *, keep: int) -> list[Quote]:
        client = self._client()
        if client is None:
            return []
        updated: list[Quote] = []
        for i in range(0, len(symbols), QUOTES_PER_REQUEST):
            batch = symbols[i:i + QUOTES_PER_REQUEST]
            if not self.budget.spend(1, keep=keep):
                self.problem = "Today's FYERS data allowance is nearly used up, so prices are paused until tomorrow"
                break
            try:
                entries = client.quotes([fyers_symbol(s) for s in batch])
            except FyersSessionExpired:
                self._expired()
                break
            except FyersError as exc:
                self.problem = f"FYERS didn't send prices: {exc}"
                logger.warning("FYERS quotes failed: %s", exc)
                break
            at = self.clock()
            fresh = [q for q in (to_quote(e, at) for e in entries) if q is not None]
            with self._lock:
                for q in fresh:
                    self._quotes[q.symbol] = q
            updated.extend(fresh)
            self.problem = None
        if updated:
            self.last_poll_at = self.clock()
            if self.on_quotes:
                self.on_quotes(updated)
        return updated

    def _client(self) -> FyersClient | None:
        with session_scope(self.session_factory) as s:
            conn = s.get(BrokerConnection, self.connection_id)
            if conn is None or fyers_service.status(conn)["status"] != fyers_service.CONNECTED:
                self.problem = "Log in to FYERS to get live prices"
                return None
            creds = fyers_service.read(conn)
        return FyersClient(creds["app_id"], creds["access_token"], self.http)

    def _expired(self) -> None:
        self.problem = "Your FYERS login has expired. Log in again to get live prices."
        with session_scope(self.session_factory) as s:
            conn = s.get(BrokerConnection, self.connection_id)
            if conn is not None:
                conn.status = fyers_service.EXPIRED
