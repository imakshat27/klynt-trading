"""Daily price history for backtests (NSE bhavcopy).

    GET  /api/v1/history              what is stored, and the import in progress
    POST /api/v1/history/import       fetch a range of past days (runs in the background)
    POST /api/v1/history/import/stop  stop after the current day
    GET  /api/v1/history/bars         one stock's daily bars (adjusted=true corrects for splits)
    GET  /api/v1/history/symbols      stocks with stored prices, by ticker
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.api.deps import Principal, current_user, get_runtime, get_session
from backend.audit.log import audit
from backend.core.database import utcnow
from backend.core.domain import ActorType
from backend.core.runtime import Runtime
from backend.market_data.adjust import adjust
from backend.market_data.history import (
    bars_for,
    coverage,
    published_through,
    symbols_like,
    to_bars,
)

router = APIRouter(prefix="/api/v1/history", tags=["history"])

MAX_YEARS = 10


class ImportJobOut(BaseModel):
    running: bool
    start: date | None
    end: date | None
    total: int
    done: int
    failed: int
    current: date | None
    message: str | None
    finished_at: datetime | None


class HistoryOut(BaseModel):
    first_date: str | None
    last_date: str | None
    trading_days: int
    failed_days: int
    stocks: int
    job: ImportJobOut


class ImportIn(BaseModel):
    years: int = Field(ge=1, le=MAX_YEARS)


class BarOut(BaseModel):
    date: str
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


@router.get("", response_model=HistoryOut)
def history_status(session: Session = Depends(get_session), runtime: Runtime = Depends(get_runtime),
                   _: Principal = Depends(current_user)) -> HistoryOut:
    return HistoryOut(**coverage(session), job=ImportJobOut(**runtime.history.job.snapshot()))


@router.post("/import", response_model=HistoryOut, status_code=202)
def start_import(body: ImportIn, session: Session = Depends(get_session), runtime: Runtime = Depends(get_runtime),
                 principal: Principal = Depends(current_user)) -> HistoryOut:
    end = published_through(utcnow())
    start = end - timedelta(days=round(365.25 * body.years))
    if not runtime.history.start(start, end):
        raise HTTPException(409, "An import is already running")
    audit(session, workspace_id=principal.workspace_id, actor_type=ActorType.USER, actor_id=principal.user_id,
          action="history.import_started", details={"from": start.isoformat(), "to": end.isoformat()})
    return HistoryOut(**coverage(session), job=ImportJobOut(**runtime.history.job.snapshot()))


@router.post("/import/stop", response_model=ImportJobOut)
def stop_import(runtime: Runtime = Depends(get_runtime), _: Principal = Depends(current_user)) -> ImportJobOut:
    runtime.history.stop()
    return ImportJobOut(**runtime.history.job.snapshot())


@router.get("/bars", response_model=list[BarOut])
def daily_bars(symbol: str = Query(min_length=1, max_length=40), start: date | None = None, end: date | None = None,
               adjusted: bool = False, session: Session = Depends(get_session),
               _: Principal = Depends(current_user)) -> list[BarOut]:
    bars = to_bars(bars_for(session, symbol, start, end))
    if adjusted:
        bars = adjust(bars).bars
    return [BarOut(date=b.trading_date.isoformat(), open=b.open, high=b.high, low=b.low, close=b.close, volume=b.volume)
            for b in bars]


@router.get("/symbols", response_model=list[str])
def stored_symbols(q: str = Query(min_length=1, max_length=40), session: Session = Depends(get_session),
                   _: Principal = Depends(current_user)) -> list[str]:
    return symbols_like(session, q.strip())
