"""NSE stocks from FYERS' public symbol master.

FYERS publishes every tradable symbol as a CSV at public.fyers.in. It is a static file, not an
API call, so it doesn't count against any rate limit. Klynt loads the NSE cash-market stocks
(EQ and BE series) into the instruments table with their real tick and lot sizes, refreshed
once a day while a FYERS connection exists.

Klynt names a stock by its plain ticker ("SBIN"); FYERS needs "NSE:SBIN-EQ". `fyers_symbol`
converts between them.
"""

from __future__ import annotations

import csv
import io
import logging
import threading
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

import httpx
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from backend.core.database import session_scope
from backend.core.models import Instrument

logger = logging.getLogger(__name__)

MASTER_URL = "https://public.fyers.in/sym_details/NSE_CM.csv"
SERIES = ("EQ", "BE")  # regular equity, and trade-for-trade stocks

# CSV columns, from FYERS' symbol master documentation
COL_NAME, COL_LOT, COL_TICK, COL_TICKER = 1, 3, 4, 9

_symbols: dict[str, str] = {}  # "SBIN" -> "NSE:SBIN-EQ"
_lock = threading.Lock()


@dataclass(frozen=True)
class MasterRow:
    symbol: str
    fyers_symbol: str
    name: str
    lot_size: Decimal
    tick_size: Decimal


def fyers_symbol(symbol: str) -> str:
    """Klynt ticker -> FYERS symbol. Falls back to the EQ series before the master has loaded."""
    with _lock:
        return _symbols.get(symbol.upper(), f"NSE:{symbol.upper()}-EQ")


def klynt_symbol(fyers: str) -> str:
    """"NSE:SBIN-EQ" -> "SBIN"."""
    rest = fyers.partition(":")[2] or fyers
    base, _, series = rest.rpartition("-")
    return base if series in SERIES and base else rest


def known_symbols() -> set[str]:
    with _lock:
        return set(_symbols)


def parse_master(text: str) -> list[MasterRow]:
    rows: dict[str, MasterRow] = {}
    for cols in csv.reader(io.StringIO(text)):
        if len(cols) <= COL_TICKER:
            continue
        ticker = cols[COL_TICKER].strip()
        if not ticker.startswith("NSE:") or ticker.rpartition("-")[2] not in SERIES:
            continue
        try:
            lot, tick = Decimal(cols[COL_LOT]), Decimal(cols[COL_TICK])
        except InvalidOperation:
            continue
        symbol = klynt_symbol(ticker)
        if not symbol or len(symbol) > 40 or lot <= 0 or tick <= 0:
            continue
        row = MasterRow(symbol, ticker, cols[COL_NAME].strip()[:200] or symbol, lot, tick)
        # If a stock appears in both series, keep EQ.
        if symbol not in rows or ticker.endswith("-EQ"):
            rows[symbol] = row
    return list(rows.values())


def sync_instruments(session_factory: sessionmaker, http: httpx.Client) -> int:
    """Download the master and upsert NSE stocks. Returns how many rows changed."""
    r = http.get(MASTER_URL, timeout=httpx.Timeout(60, connect=10))
    r.raise_for_status()
    rows = parse_master(r.text)
    if len(rows) < 100:  # a truncated or changed file: keep what we have
        raise ValueError(f"FYERS symbol master looks wrong ({len(rows)} stocks)")
    changed = 0
    with session_scope(session_factory) as s:
        existing = {i.symbol: i for i in s.scalars(select(Instrument).where(Instrument.exchange == "NSE"))}
        for row in rows:
            ins = existing.get(row.symbol)
            if ins is None:
                s.add(Instrument(symbol=row.symbol, exchange="NSE", name=row.name, segment="EQ",
                                 tick_size=row.tick_size, lot_size=row.lot_size))
                changed += 1
            elif (ins.tick_size, ins.lot_size) != (row.tick_size, row.lot_size):
                ins.tick_size, ins.lot_size = row.tick_size, row.lot_size
                changed += 1
    with _lock:
        _symbols.clear()
        _symbols.update({row.symbol: row.fyers_symbol for row in rows})
    logger.info("FYERS symbol master: %d NSE stocks, %d changed", len(rows), changed)
    return changed
