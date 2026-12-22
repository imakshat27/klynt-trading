"""Real orders suggested by strategies, waiting for the user's answer.

    GET  /api/v1/suggestions                the latest, newest first (?run_id= for one strategy)
    GET  /api/v1/suggestions/{id}/preview   what would be sent at the current price
    POST /api/v1/suggestions/{id}/approve   send exactly this quantity and price limit
    POST /api/v1/suggestions/{id}/dismiss
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import Principal, current_user, get_runtime, get_session
from backend.core.database import utcnow
from backend.core.domain import OrderStatus, Side
from backend.core.models import OrderSuggestion, StrategyRun, StrategyRunDay
from backend.core.runtime import Runtime
from backend.execution.approvals import Approvals, order_of, state_of
from backend.execution.service import OrderError
from backend.strategies.runtime.suggestions import closes_at

router = APIRouter(prefix="/api/v1/suggestions", tags=["strategies"])


class SuggestionOut(BaseModel):
    id: str
    run_id: str
    strategy: str
    symbol: str
    side: Side
    created_at: datetime
    signal_date: str
    close: Decimal
    note: str  # the numbers behind the decision
    expires_at: datetime
    state: Literal["open", "sending", "sent", "dismissed", "withdrawn", "expired"]
    order_id: str | None
    order_status: OrderStatus | None
    filled_quantity: Decimal | None
    average_price: Decimal | None
    problem: str | None  # why the last try was refused


class PreviewOut(BaseModel):
    side: Side
    blocked: str | None
    quantity: int
    limit_price: Decimal | None
    last_price: Decimal | None
    value: Decimal | None
    charges: Decimal | None
    warnings: list[str]


class ApproveIn(BaseModel):
    quantity: int = Field(ge=1, le=10_000_000)
    limit_price: Decimal = Field(gt=0, le=10_000_000, decimal_places=4)


class ApprovedOut(BaseModel):
    order_id: str
    status: OrderStatus
    rejection_reason: str | None


@router.get("", response_model=list[SuggestionOut])
def list_suggestions(run_id: str | None = None, limit: int = Query(default=30, ge=1, le=100),
                     session: Session = Depends(get_session),
                     me: Principal = Depends(current_user)) -> list[SuggestionOut]:
    query = select(OrderSuggestion, StrategyRun.strategy).join(StrategyRun).where(
        OrderSuggestion.workspace_id == me.workspace_id)
    if run_id:
        query = query.where(OrderSuggestion.run_id == run_id)
    now, out = utcnow(), []
    for row, strategy in session.execute(
            query.order_by(OrderSuggestion.signal_date.desc(), OrderSuggestion.created_at.desc()).limit(limit)):
        order, day = order_of(session, row), session.get(StrategyRunDay, (row.run_id, row.signal_date))
        out.append(SuggestionOut(
            id=row.id, run_id=row.run_id, strategy=strategy, symbol=row.symbol, side=Side(row.side),
            created_at=row.created_at, signal_date=row.signal_date, close=row.close, note=day.note if day else "",
            expires_at=closes_at(row.expires_on), state=state_of(row, order, now),
            order_id=order.id if order else None, order_status=OrderStatus(order.status) if order else None,
            filled_quantity=order.filled_quantity if order else None,
            average_price=order.average_price if order else None,
            problem=order.rejection_reason if order and order.status == OrderStatus.REJECTED.value else None))
    return out


@router.get("/{suggestion_id}/preview", response_model=PreviewOut)
def preview(suggestion_id: str, session: Session = Depends(get_session), runtime: Runtime = Depends(get_runtime),
            me: Principal = Depends(current_user)) -> PreviewOut:
    session.commit()  # let go of the database before calling the broker
    try:
        return PreviewOut(**vars(Approvals(runtime).preview(me.workspace_id, suggestion_id)))
    except OrderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc


@router.post("/{suggestion_id}/approve", response_model=ApprovedOut)
def approve(suggestion_id: str, body: ApproveIn, session: Session = Depends(get_session),
            runtime: Runtime = Depends(get_runtime), me: Principal = Depends(current_user)) -> ApprovedOut:
    session.commit()
    try:
        order = Approvals(runtime).approve(me.workspace_id, me.user_id, suggestion_id, quantity=body.quantity,
                                           limit_price=body.limit_price)
    except OrderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
    return ApprovedOut(order_id=order.id, status=OrderStatus(order.status), rejection_reason=order.rejection_reason)


@router.post("/{suggestion_id}/dismiss", status_code=204)
def dismiss(suggestion_id: str, session: Session = Depends(get_session), runtime: Runtime = Depends(get_runtime),
            me: Principal = Depends(current_user)) -> None:
    session.commit()
    try:
        Approvals(runtime).dismiss(me.workspace_id, me.user_id, suggestion_id)
    except OrderError as exc:
        raise HTTPException(exc.status_code, str(exc)) from exc
