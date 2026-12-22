"""Daily price history for every NSE stock, from NSE's free bhavcopy files.

After each trading day NSE publishes a "bhavcopy": one zipped CSV with the open, high, low,
close and volume of every security traded that day. Klynt downloads one file per day, keeps the
regular stocks (series EQ and BE), and stores them in `daily_bars`. Backtests replay these bars.

Two file formats exist. NSE switched on 8 July 2024:
    before: archives.nseindia.com/content/historical/EQUITIES/2023/JAN/cm02JAN2023bhav.csv.zip
    after:  nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_20240708_F_0000.csv.zip
A day with no file (404) was a weekend or market holiday.

These are public files rather than an API, but NSE's servers dislike fast automated traffic, so
the importer fetches one file at a time with a pause between them and never fetches a day twice.
"""

from __future__ import annotations

import csv
import io
import logging
import threading
import time
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import case, delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.core.database import session_scope, utcnow
from backend.core.models import DailyBar, PriceHistoryDay
from backend.market_data.feed import IST

logger = logging.getLogger(__name__)

NEW_FORMAT_FROM = date(2024, 7, 8)
SERIES = ("EQ", "BE")
PAUSE_SECONDS = 1.0  # between downloads, to stay polite to NSE's servers
PUBLISHED_AFTER = (18, 30)  # IST: the day's file is reliably up by early evening
HEADERS = {  # NSE refuses requests that don't look like a browser
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept": "*/*",
}

IMPORTED, NO_TRADING, FAILED = "imported", "no_trading", "failed"


@dataclass(frozen=True)
class Bar:
    symbol: str
    trading_date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


def url_for(day: date) -> str:
    if day >= NEW_FORMAT_FROM:
        return f"https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{day:%Y%m%d}_F_0000.csv.zip"
    mon = day.strftime("%b").upper()
    return f"https://archives.nseindia.com/content/historical/EQUITIES/{day:%Y}/{mon}/cm{day:%d}{mon}{day:%Y}bhav.csv.zip"


# Column names in each format: symbol, series, open, high, low, close, volume
_NEW = ("TckrSymb", "SctySrs", "OpnPric", "HghPric", "LwPric", "ClsPric", "TtlTradgVol")
_OLD = ("SYMBOL", "SERIES", "OPEN", "HIGH", "LOW", "CLOSE", "TOTTRDQTY")


def parse(raw: bytes, day: date) -> list[Bar]:
    """The stocks (EQ/BE) in one zipped bhavcopy. Rows that don't parse are skipped."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
        text = z.read(name).decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    fields = [f.strip() for f in reader.fieldnames or []]
    cols = _NEW if _NEW[0] in fields else _OLD
    sym, ser, o, h, lo, c, v = cols
    bars: dict[str, Bar] = {}
    for row in reader:
        row = {(k or "").strip(): (val or "").strip() for k, val in row.items()}
        if row.get(ser) not in SERIES or not row.get(sym):
            continue
        try:
            bar = Bar(symbol=row[sym], trading_date=day, open=Decimal(row[o]), high=Decimal(row[h]),
                      low=Decimal(row[lo]), close=Decimal(row[c]), volume=int(Decimal(row[v] or "0")))
        except (InvalidOperation, ValueError, KeyError):
            continue
        bars.setdefault(bar.symbol, bar)  # a stock appears once per day; keep the first if not
    return list(bars.values())


def download(http: httpx.Client, day: date) -> list[Bar] | None:
    """One day's bars, or None if NSE has no file for that day (a weekend or holiday)."""
    r = http.get(url_for(day), headers=HEADERS, timeout=30, follow_redirects=True)
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return parse(r.content, day)


def save_day(session: Session, day: date, bars: list[Bar] | None, error: str | None = None) -> None:
    """Replace a day's bars and record how the fetch went, in the caller's transaction."""
    key = day.isoformat()
    if error is None:
        session.execute(delete(DailyBar).where(DailyBar.trading_date == key))
        session.add_all(DailyBar(exchange="NSE", symbol=b.symbol, trading_date=key, open=b.open, high=b.high,
                                 low=b.low, close=b.close, volume=b.volume) for b in bars or [])
    status = FAILED if error else (IMPORTED if bars else NO_TRADING)
    row = session.get(PriceHistoryDay, key) or PriceHistoryDay(trading_date=key)
    row.status, row.rows, row.error, row.fetched_at = status, len(bars or []), error, utcnow()
    session.add(row)


def published_through(now: datetime) -> date:
    """The latest day whose file should be up: today after the evening, else yesterday."""
    local = now.astimezone(IST)
    today = local.date()
    return today if (local.hour, local.minute) >= PUBLISHED_AFTER else today - timedelta(days=1)


def days_to_fetch(session: Session, start: date, end: date) -> list[date]:
    """Weekdays in [start, end] still to fetch: never tried, failed, or a "no trading" answer
    given within two days of the date (NSE's file may just have been late)."""
    rows = session.execute(select(PriceHistoryDay.trading_date, PriceHistoryDay.status, PriceHistoryDay.fetched_at)
                           .where(PriceHistoryDay.trading_date.between(start.isoformat(), end.isoformat())))
    done = set()
    for key, status, fetched_at in rows:
        settled = fetched_at.astimezone(IST).date() >= date.fromisoformat(key) + timedelta(days=2)
        if status == IMPORTED or (status == NO_TRADING and settled):
            done.add(key)
    out, d = [], start
    while d <= end:
        if d.weekday() < 5 and d.isoformat() not in done:
            out.append(d)
        d += timedelta(days=1)
    return out


def coverage(session: Session) -> dict:
    first, last, days = session.execute(select(
        func.min(PriceHistoryDay.trading_date), func.max(PriceHistoryDay.trading_date),
        func.count()).where(PriceHistoryDay.status == IMPORTED)).one()
    failed = session.scalar(select(func.count()).select_from(PriceHistoryDay)
                            .where(PriceHistoryDay.status == FAILED))
    stocks = session.scalar(select(func.count(func.distinct(DailyBar.symbol)))
                            .where(DailyBar.trading_date == last)) if last else 0
    return {"first_date": first, "last_date": last, "trading_days": days or 0,
            "failed_days": failed or 0, "stocks": stocks or 0}


def bars_for(session: Session, symbol: str, start: date | None = None, end: date | None = None) -> list[DailyBar]:
    q = select(DailyBar).where(DailyBar.exchange == "NSE", DailyBar.symbol == symbol.upper())
    if start:
        q = q.where(DailyBar.trading_date >= start.isoformat())
    if end:
        q = q.where(DailyBar.trading_date <= end.isoformat())
    return list(session.scalars(q.order_by(DailyBar.trading_date)))


def to_bars(rows: list[DailyBar]) -> list[Bar]:
    return [Bar(symbol=r.symbol, trading_date=date.fromisoformat(r.trading_date), open=r.open, high=r.high,
                low=r.low, close=r.close, volume=r.volume) for r in rows]


def symbols_like(session: Session, q: str, limit: int = 12) -> list[str]:
    """Stocks with stored prices on the latest day whose ticker starts with, then contains, `q`."""
    last = coverage_end(session)
    if not last:
        return []
    q = q.upper()
    return list(session.scalars(
        select(DailyBar.symbol).where(DailyBar.trading_date == last, DailyBar.symbol.contains(q, autoescape=True))
        .order_by(case((DailyBar.symbol == q, 0), (DailyBar.symbol.startswith(q, autoescape=True), 1), else_=2),
                  DailyBar.symbol).limit(limit)))


def coverage_end(session: Session) -> str | None:
    return session.scalar(select(func.max(PriceHistoryDay.trading_date)).where(PriceHistoryDay.status == IMPORTED))


@dataclass
class ImportJob:
    """Progress of the one import that may run at a time, shown in the web app."""

    running: bool = False
    start: date | None = None
    end: date | None = None
    total: int = 0
    done: int = 0
    failed: int = 0
    current: date | None = None
    message: str | None = None
    finished_at: datetime | None = None
    _stop: threading.Event = field(default_factory=threading.Event, repr=False)

    def snapshot(self) -> dict:
        return {"running": self.running, "start": self.start, "end": self.end, "total": self.total,
                "done": self.done, "failed": self.failed, "current": self.current,
                "message": self.message, "finished_at": self.finished_at}


class HistoryImporter:
    """Fetches days one by one on a background thread. One import at a time."""

    def __init__(self, session_factory: sessionmaker, http: httpx.Client,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.session_factory, self.http, self.sleep = session_factory, http, sleep
        self.job = ImportJob()
        self._lock = threading.Lock()

    def start(self, start: date, end: date, *, wait: bool = False) -> bool:
        """Begin importing [start, end]. False if an import is already running."""
        with self._lock:
            if self.job.running:
                return False
            with session_scope(self.session_factory) as s:
                days = days_to_fetch(s, start, end)
            self.job = ImportJob(running=True, start=start, end=end, total=len(days))
        if wait:
            self._run(days)
        else:
            threading.Thread(target=self._run, args=(days,), name="price-history", daemon=True).start()
        return True

    def stop(self) -> None:
        self.job._stop.set()

    def _run(self, days: list[date]) -> None:
        job = self.job
        try:
            for i, day in enumerate(days):
                if job._stop.is_set():
                    job.message = "Stopped. Days already fetched are kept; start again to continue."
                    break
                job.current = day
                self._fetch_one(day, job)
                job.done += 1
                if i < len(days) - 1:
                    self.sleep(PAUSE_SECONDS)
            else:
                job.message = (f"{job.failed} days couldn't be fetched; importing again retries them"
                               if job.failed else None)
        finally:
            job.running, job.current, job.finished_at = False, None, utcnow()

    def _fetch_one(self, day: date, job: ImportJob) -> None:
        try:
            bars, error = download(self.http, day), None
        except (httpx.HTTPError, zipfile.BadZipFile, StopIteration) as exc:
            bars, error = None, f"{type(exc).__name__}: {exc}"[:500]
            job.failed += 1
            logger.warning("Bhavcopy for %s failed: %s", day, error)
        with session_scope(self.session_factory) as s:
            save_day(s, day, bars, error)

    def catch_up(self, now: datetime | None = None, lookback_days: int = 7, since: date | None = None) -> bool:
        """Fetch the last week's missing days (or further back, from `since`), e.g. each evening.
        Runs only once some history exists: the first import is the user's choice."""
        with session_scope(self.session_factory) as s:
            if not coverage(s)["last_date"]:
                return False
        end = published_through(now or utcnow())
        start = end - timedelta(days=lookback_days)
        return self.start(min(start, since) if since else start, end, wait=True)
