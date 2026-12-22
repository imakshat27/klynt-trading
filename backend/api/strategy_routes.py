"""Strategies running on paper.

    POST   /api/v1/strategies/runs              start one
    GET    /api/v1/strategies/runs              all of them, newest first
    GET    /api/v1/strategies/runs/{id}         one, with its daily log and events
    POST   /api/v1/strategies/runs/{id}/pause   keep what it holds, stop trading
    POST   /api/v1/strategies/runs/{id}/resume
    POST   /api/v1/strategies/runs/{id}/live    suggest real orders up to a budget, or stop
    POST   /api/v1/strategies/runs/{id}/stop    sell at the next open and finish
    DELETE /api/v1/strategies/runs/{id}         only once stopped
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import Principal, current_user, get_runtime, get_session
from backend.backtesting.book import paise
from backend.core.models import StrategyRun, StrategyRunDay, StrategyRunEvent
from backend.core.runtime import Runtime
from backend.strategies.base import Signal
from backend.strategies.runtime import RunError, RunInput, next_order
from backend.strategies.runtime.suggestions import shares_bought

router = APIRouter(prefix="/api/v1/strategies/runs", tags=["strategies"])


class RunIn(BaseModel):
    strategy: str = Field(max_length=40)
    params: dict[str, float] = Field(default_factory=dict, max_length=20)
    symbol: str = Field(min_length=1, max_length=40)
    capital: Decimal = Field(ge=100, le=1_000_000_000, decimal_places=2)
    slippage_pct: Decimal = Field(default=Decimal("0.1"), ge=0, le=5, decimal_places=4)


class LiveIn(BaseModel):
    budget: Decimal | None = Field(ge=100, le=1_000_000_000, decimal_places=2)  # null: stop suggesting


class PositionOut(BaseModel):
    quantity: int
    entry_date: str
    entry_price: Decimal
    pnl: Decimal  # after the charges paid so far


class RunOut(BaseModel):
    id: str
    created_at: datetime
    strategy: str
    params: dict[str, float]
    symbol: str
    capital: Decimal
    status: Literal["running", "paused", "stopping", "stopped"]
    begins: str  # first day it may trade
    last_day: str
    last_price_day: str
    last_close: Decimal
    equity: Decimal
    benchmark: Decimal
    cash: Decimal
    position: PositionOut | None
    next_order: Signal  # HOLD = nothing to do at the next open
    problem: str | None
    live_budget: Decimal | None  # None: paper only


class DayOut(BaseModel):
    trading_date: str
    close: Decimal
    equity: Decimal
    benchmark: Decimal
    drawdown_pct: float
    signal: Signal
    note: str
    active: bool


class EventOut(BaseModel):
    id: int
    trading_date: str
    created_at: datetime
    kind: str
    quantity: int | None
    price: Decimal | None
    charges: Decimal | None
    pnl: Decimal | None
    detail: str


class RunDetailOut(RunOut):
    live_shares: int  # real shares bought through it and not yet sold
    days: list[DayOut]  # oldest first
    events: list[EventOut]  # newest first


def _out(run: StrategyRun) -> dict:
    p = run.book["position"]
    return {
        **{k: getattr(run, k) for k in ("id", "created_at", "strategy", "params", "symbol", "capital", "status",
                                        "last_day", "last_price_day", "last_close", "equity", "benchmark", "problem",
                                        "live_budget")},
        "begins": run.schedule[0]["from"], "cash": Decimal(run.book["cash"]), "next_order": next_order(run),
        "position": p and PositionOut(
            quantity=p["quantity"], entry_date=p["entry_date"], entry_price=Decimal(p["entry_price"]),
            pnl=paise(p["quantity"] * (run.last_close - Decimal(p["entry_price"])) - Decimal(p["costs"]))),
    }


def _detail(session: Session, principal: Principal, run_id: str) -> RunDetailOut:
    session.expire_all()  # the runner saves in its own session
    run = session.get(StrategyRun, run_id)
    if run is None or run.workspace_id != principal.workspace_id:
        raise HTTPException(404, "Strategy not found")
    days, peak = [], run.capital
    for d in session.scalars(select(StrategyRunDay).where(StrategyRunDay.run_id == run_id)
                             .order_by(StrategyRunDay.trading_date)):
        peak = max(peak, d.equity)
        days.append(DayOut(trading_date=d.trading_date, close=d.close, equity=d.equity, benchmark=d.benchmark,
                           drawdown_pct=round((float(d.equity / peak) - 1) * 100, 3), signal=Signal(d.signal),
                           note=d.note, active=d.active))
    events = session.scalars(select(StrategyRunEvent).where(StrategyRunEvent.run_id == run_id)
                             .order_by(StrategyRunEvent.id.desc()))
    return RunDetailOut(**_out(run), days=days, live_shares=shares_bought(session, run),
                        events=[EventOut(**{k: getattr(e, k) for k in EventOut.model_fields}) for e in events])


@contextmanager
def _explained() -> Iterator[None]:
    try:
        yield
    except RunError as exc:
        raise HTTPException(422, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(404, "Strategy not found") from exc


@router.post("", response_model=RunDetailOut, status_code=201)
def start_run(body: RunIn, session: Session = Depends(get_session), runtime: Runtime = Depends(get_runtime),
              me: Principal = Depends(current_user)) -> RunDetailOut:
    session.commit()  # let go of the database before the runner writes in its own session
    with _explained():
        run_id = runtime.strategies.start(me.workspace_id, me.user_id, RunInput(**body.model_dump()))
    return _detail(session, me, run_id)


@router.get("", response_model=list[RunOut])
def list_runs(session: Session = Depends(get_session), me: Principal = Depends(current_user)) -> list[RunOut]:
    rows = session.scalars(select(StrategyRun).where(StrategyRun.workspace_id == me.workspace_id)
                           .order_by(StrategyRun.created_at.desc()).limit(100))
    return [RunOut(**_out(r)) for r in rows]


@router.get("/{run_id}", response_model=RunDetailOut)
def get_run(run_id: str, session: Session = Depends(get_session),
            me: Principal = Depends(current_user)) -> RunDetailOut:
    return _detail(session, me, run_id)


@router.post("/{run_id}/live", response_model=RunDetailOut)
def set_live(run_id: str, body: LiveIn, session: Session = Depends(get_session),
             runtime: Runtime = Depends(get_runtime), me: Principal = Depends(current_user)) -> RunDetailOut:
    session.commit()
    with _explained():
        runtime.strategies.set_live(me.workspace_id, me.user_id, run_id, body.budget)
    return _detail(session, me, run_id)


@router.post("/{run_id}/{action}", response_model=RunDetailOut)
def control_run(run_id: str, action: Literal["pause", "resume", "stop"], session: Session = Depends(get_session),
                runtime: Runtime = Depends(get_runtime), me: Principal = Depends(current_user)) -> RunDetailOut:
    session.commit()
    with _explained():
        getattr(runtime.strategies, action)(me.workspace_id, me.user_id, run_id)
    return _detail(session, me, run_id)


@router.delete("/{run_id}", status_code=204)
def delete_run(run_id: str, session: Session = Depends(get_session), runtime: Runtime = Depends(get_runtime),
               me: Principal = Depends(current_user)) -> None:
    session.commit()
    with _explained():
        runtime.strategies.delete(me.workspace_id, me.user_id, run_id)
