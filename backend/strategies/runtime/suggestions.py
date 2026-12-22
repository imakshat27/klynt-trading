"""Turn a paper run's next order into a suggestion for a real one.

A run with a live budget leaves a suggestion each evening its strategy wants to trade. It is only a
row in the database: nothing here can reach a broker. backend/execution/approvals.py sends an order
once the user approves the suggestion.

Real holdings can differ from the paper ones, because the user may have dismissed a suggestion or
switched this on halfway. So suggestions compare what the strategy wants to hold with the shares
really bought through this run:
    wants shares, none bought, and it is buying now   -> suggest BUY
    wants none, but some were bought                  -> suggest SELL, again each day until sold
A missed purchase isn't chased at a later price; the next buy signal is a new chance.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, time, timedelta
from fractions import Fraction

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.domain import ExecutionMode, OrderOrigin, OrderStatus, Side
from backend.core.models import Order, OrderSuggestion, PriceHistoryDay, StrategyRun
from backend.events.outbox import record_event
from backend.market_data.adjust import adjust
from backend.market_data.feed import IST
from backend.market_data.history import NO_TRADING, bars_for, to_bars
from backend.strategies.base import Signal

PENDING, SENT, DISMISSED, WITHDRAWN = "pending", "sent", "dismissed", "withdrawn"
MARKET_CLOSES = time(15, 30)


def closes_at(day: str) -> datetime:
    return datetime.combine(date.fromisoformat(day), MARKET_CLOSES, tzinfo=IST)


def next_session(s: Session, day: date) -> date:
    """The weekday after `day`, skipping days NSE is already known to have been closed."""
    while True:
        day += timedelta(days=1)
        known = s.get(PriceHistoryDay, day.isoformat())
        if day.weekday() < 5 and not (known and known.status == NO_TRADING):
            return day


def shares_bought(s: Session, run: StrategyRun) -> int:
    """Real shares this run's approved orders have bought and not yet sold, after any splits."""
    orders = s.scalars(select(Order).where(
        Order.workspace_id == run.workspace_id, Order.origin == OrderOrigin.STRATEGY.value,
        Order.origin_ref == run.id, Order.mode == ExecutionMode.LIVE.value, Order.filled_quantity > 0)).all()
    if not orders:
        return 0
    bars = bars_for(s, run.symbol, date.fromisoformat(run.prices_from), date.fromisoformat(run.last_day))
    splits = adjust(to_bars(bars)).adjustments
    total = Fraction(0)
    for o in orders:
        shares, traded = Fraction(int(o.filled_quantity)), o.created_at.astimezone(IST).date()
        for split in splits:
            if split.day > traded:
                shares /= split.ratio
        total += shares if o.side == Side.BUY.value else -shares
    return max(int(total), 0)


def _wanted(s: Session, run: StrategyRun) -> Side | None:
    order = Signal(run.book["order"])
    wants_shares = order is Signal.BUY or (run.book["position"] and order is not Signal.SELL)
    bought = shares_bought(s, run)
    if bought and not wants_shares:
        return Side.SELL
    return Side.BUY if order is Signal.BUY and not bought else None


def refresh(s: Session, run: StrategyRun, now: datetime, *, on: bool, active: Callable[[date], bool]) -> None:
    """Bring the run's suggestion in line with its latest decision. `on` is False when the run isn't
    trading or is missing prices; `active` says whether the run may trade on a day."""
    expires = next_session(s, date.fromisoformat(run.last_day))
    side = None
    if on and run.live_budget is not None and active(expires) and closes_at(expires.isoformat()) > now:
        side = _wanted(s, run)

    current = None
    for row in s.scalars(select(OrderSuggestion).where(OrderSuggestion.run_id == run.id)):
        if row.signal_date == run.last_day:
            current = row
        if row.status == SENT and s.scalar(select(Order.status).where(
                Order.client_order_id == row.client_order_id)) == OrderStatus.REJECTED.value:
            row.status = PENDING  # nothing was bought or sold, so it is unanswered again
        if row.status == PENDING and closes_at(row.expires_on) > now and (
                side is None or row.signal_date != run.last_day or row.side != side.value):
            row.status = WITHDRAWN
    if side is None:
        return
    if current is None:
        current = OrderSuggestion(workspace_id=run.workspace_id, run_id=run.id, symbol=run.symbol,
                                  signal_date=run.last_day, status=PENDING)
        s.add(current)
    elif current.status not in (PENDING, WITHDRAWN):
        return  # already answered
    new = current.id is None or current.status == WITHDRAWN
    current.status, current.side, current.close = PENDING, side.value, run.last_close
    current.expires_on = expires.isoformat()  # moves on if the expected day turned out to be a holiday
    s.flush()
    if new:
        record_event(s, event_type="suggestion.created", workspace_id=run.workspace_id, correlation_id=current.id,
                     source="strategies", payload={"suggestion_id": current.id, "run_id": run.id,
                                                   "symbol": run.symbol, "side": side.value})
