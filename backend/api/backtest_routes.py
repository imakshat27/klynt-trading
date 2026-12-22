"""Strategy templates and backtests.

    GET    /api/v1/strategies/templates   the built-in strategies and their settings
    POST   /api/v1/backtests              run one on stored prices; the result is saved
    GET    /api/v1/backtests              past runs, newest first (headline numbers only)
    GET    /api/v1/backtests/{id}         one run in full
    DELETE /api/v1/backtests/{id}
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, defer

from backend.api.deps import Principal, current_user, get_session
from backend.backtesting.service import BacktestError, BacktestInput, run_backtest
from backend.core.models import Backtest
from backend.strategies.templates import TEMPLATES

router = APIRouter(prefix="/api/v1", tags=["strategies"])


class ParamOut(BaseModel):
    key: str
    label: str
    default: float
    min: float
    max: float
    help: str
    unit: str
    whole: bool


class TemplateOut(BaseModel):
    key: str
    name: str
    summary: str
    idea: str
    weakness: str
    params: list[ParamOut]


class BacktestIn(BaseModel):
    strategy: str = Field(max_length=40)
    params: dict[str, float] = Field(default_factory=dict, max_length=20)
    symbol: str = Field(min_length=1, max_length=40)
    start: date
    end: date
    capital: Decimal = Field(ge=100, le=1_000_000_000, decimal_places=2)
    slippage_pct: Decimal = Field(default=Decimal("0.1"), ge=0, le=5, decimal_places=4)


class SummaryOut(BaseModel):
    final: Decimal
    benchmark_final: Decimal
    total_costs: Decimal
    trades: int
    open_trade: bool
    return_pct: float
    benchmark_return_pct: float
    annual_return_pct: float | None
    max_drawdown_pct: float
    benchmark_max_drawdown_pct: float
    win_rate_pct: float | None
    profit_factor: float | None
    sharpe: float | None
    time_invested_pct: float


class BacktestOut(BaseModel):
    id: str
    created_at: datetime
    strategy: str
    params: dict[str, float]
    symbol: str
    start_date: str
    end_date: str
    capital: Decimal
    slippage_pct: Decimal
    summary: SummaryOut


class TradeOut(BaseModel):
    entry_date: str
    entry_price: Decimal
    quantity: int
    exit_date: str | None
    exit_price: Decimal | None
    costs: Decimal
    pnl: Decimal
    return_pct: float
    days: int


class AdjustmentOut(BaseModel):
    date: str
    ratio: str


class BacktestDetailOut(BacktestOut):
    curve: list[tuple[str, float, float, float]]  # date, strategy value, buy-and-hold value, drawdown %
    trades: list[TradeOut]
    adjustments: list[AdjustmentOut]
    warnings: list[str]


def _out(b: Backtest) -> dict:
    return {k: getattr(b, k) for k in BacktestOut.model_fields}


def _get(session: Session, principal: Principal, backtest_id: str) -> Backtest:
    row = session.get(Backtest, backtest_id)
    if row is None or row.workspace_id != principal.workspace_id:
        raise HTTPException(404, "Backtest not found")
    return row


@router.get("/strategies/templates", response_model=list[TemplateOut])
def templates(_: Principal = Depends(current_user)) -> list[TemplateOut]:
    return [TemplateOut(key=t.key, name=t.name, summary=t.summary, idea=t.idea, weakness=t.weakness,
                        params=[ParamOut(**{f: getattr(p, f) for f in ParamOut.model_fields}) for p in t.params])
            for t in TEMPLATES.values()]


@router.post("/backtests", response_model=BacktestDetailOut, status_code=201)
def create_backtest(body: BacktestIn, session: Session = Depends(get_session),
                    principal: Principal = Depends(current_user)) -> BacktestDetailOut:
    try:
        row = run_backtest(session, principal.workspace_id, BacktestInput(**body.model_dump()))
    except BacktestError as exc:
        raise HTTPException(422, str(exc)) from exc
    return BacktestDetailOut(**_out(row), **row.detail)


@router.get("/backtests", response_model=list[BacktestOut])
def list_backtests(limit: int = Query(default=20, ge=1, le=100), session: Session = Depends(get_session),
                   principal: Principal = Depends(current_user)) -> list[BacktestOut]:
    rows = session.scalars(select(Backtest).options(defer(Backtest.detail))
                           .where(Backtest.workspace_id == principal.workspace_id)
                           .order_by(Backtest.created_at.desc()).limit(limit))
    return [BacktestOut(**_out(b)) for b in rows]


@router.get("/backtests/{backtest_id}", response_model=BacktestDetailOut)
def get_backtest(backtest_id: str, session: Session = Depends(get_session),
                 principal: Principal = Depends(current_user)) -> BacktestDetailOut:
    row = _get(session, principal, backtest_id)
    return BacktestDetailOut(**_out(row), **row.detail)


@router.delete("/backtests/{backtest_id}", status_code=204)
def delete_backtest(backtest_id: str, session: Session = Depends(get_session),
                    principal: Principal = Depends(current_user)) -> None:
    session.delete(_get(session, principal, backtest_id))
