"""Send a strategy's suggested order to the live broker, once the user has approved it.

FYERS' API terms (clause 6) don't allow unattended live trading, so this is the only way a
strategy's order can go live, and it only runs when the user clicks approve. They approve an exact
quantity and price limit, and that is what is sent: always a LIMIT order, so the price can't run away
between looking and clicking. The order then passes the same risk checks as any other.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.audit.log import audit
from backend.backtesting.book import affordable, paise
from backend.backtesting.costs import charges
from backend.core.database import session_scope, utcnow
from backend.core.domain import (
    ActorType,
    ExecutionMode,
    OrderOrigin,
    OrderStatus,
    OrderType,
    Side,
)
from backend.core.models import Instrument, Order, OrderSuggestion, StrategyRun
from backend.core.runtime import Runtime
from backend.execution.service import (
    ExecutionService,
    OrderError,
    OrderInput,
    default_connection,
    get_policy,
)
from backend.risk.engine import is_market_open
from backend.strategies.runtime.suggestions import (
    DISMISSED,
    PENDING,
    SENT,
    closes_at,
    shares_bought,
)

# How far past the best price the limit goes, so the order normally fills at once.
LIMIT_ROOM = Decimal("0.003")
SENDING_GRACE = timedelta(seconds=60)


@dataclass
class Preview:
    """What would be sent now. `blocked` says why nothing can be."""

    side: Side
    blocked: str | None = None
    quantity: int = 0
    limit_price: Decimal | None = None
    last_price: Decimal | None = None
    value: Decimal | None = None
    charges: Decimal | None = None
    warnings: list[str] = field(default_factory=list)


def order_of(s: Session, row: OrderSuggestion) -> Order | None:
    if row.client_order_id is None:
        return None
    return s.scalars(select(Order).where(Order.client_order_id == row.client_order_id)).first()


def state_of(row: OrderSuggestion, order: Order | None, now: datetime) -> str:
    """open | sending | sent | dismissed | withdrawn | expired. A rejected order bought nothing, so
    its suggestion is open again until it expires."""
    if row.status == SENT:
        if order is None and row.sent_at and now - row.sent_at < SENDING_GRACE:
            return "sending"
        # No order after a minute: Klynt stopped before saving one, so nothing went out.
        if order is not None and order.status != OrderStatus.REJECTED.value:
            return "sent"
    elif row.status != PENDING:
        return row.status
    return "open" if now < closes_at(row.expires_on) else "expired"


class Approvals:
    def __init__(self, runtime: Runtime) -> None:
        self.rt = runtime
        self.execution = ExecutionService(runtime)

    def preview(self, workspace_id: str, suggestion_id: str) -> Preview:
        p, _ = self._look(workspace_id, suggestion_id, utcnow())
        return p

    def approve(self, workspace_id: str, user_id: str | None, suggestion_id: str, *, quantity: int,
                limit_price: Decimal) -> Order:
        now = utcnow()
        current, connection_id = self._look(workspace_id, suggestion_id, now)
        if current.blocked:
            raise OrderError(current.blocked, 409)
        side = current.side
        with self.rt.strategies.lock, session_scope(self.rt.session_factory) as s:
            row, run = _load(s, workspace_id, suggestion_id)
            order = order_of(s, row)
            if state_of(row, order, now) != "open" or row.side != side.value:  # e.g. clicked twice
                raise OrderError("This suggestion has already been dealt with", 409)
            if side is Side.BUY:
                cost = quantity * limit_price
                if cost + charges(cost, buy=True) > (run.live_budget or 0):
                    raise OrderError("That is more than this strategy's live budget", 422)
            elif quantity > current.quantity:
                raise OrderError(f"Only {current.quantity} shares can be sold", 422)
            # The id is saved before the order exists, so approving twice can't send two orders.
            if row.client_order_id is None or order is not None:
                row.attempts += 1
                row.client_order_id = f"{row.id}-{row.attempts}"
            row.status, row.sent_at = SENT, now
            client_order_id, run_id, symbol = row.client_order_id, run.id, row.symbol
            audit(s, workspace_id=workspace_id, actor_type=ActorType.USER, actor_id=user_id,
                  action="suggestion.approved", correlation_id=row.id,
                  details={"suggestion_id": row.id, "run_id": run.id, "symbol": symbol, "side": side.value,
                           "quantity": quantity, "limit_price": str(limit_price)})
        try:
            return self.execution.submit(workspace_id, None, OrderInput(
                symbol=symbol, side=side, order_type=OrderType.LIMIT, quantity=Decimal(quantity),
                limit_price=limit_price, origin=OrderOrigin.STRATEGY, origin_ref=run_id,
                client_order_id=client_order_id, connection_id=connection_id, approved_by=user_id))
        except Exception:
            with self.rt.strategies.lock, session_scope(self.rt.session_factory) as s:
                row, _ = _load(s, workspace_id, suggestion_id)
                if order_of(s, row) is None:  # it failed before anything was sent
                    row.status = PENDING
            raise

    def dismiss(self, workspace_id: str, user_id: str | None, suggestion_id: str) -> None:
        with self.rt.strategies.lock, session_scope(self.rt.session_factory) as s:
            row, run = _load(s, workspace_id, suggestion_id)
            if state_of(row, order_of(s, row), utcnow()) != "open":
                raise OrderError("This suggestion has already been dealt with", 409)
            row.status = DISMISSED
            audit(s, workspace_id=workspace_id, actor_type=ActorType.USER, actor_id=user_id,
                  action="suggestion.dismissed", correlation_id=row.id,
                  details={"suggestion_id": row.id, "run_id": run.id, "symbol": row.symbol, "side": row.side})

    def _look(self, workspace_id: str, suggestion_id: str, now: datetime) -> tuple[Preview, str]:
        """Check everything that could stop the order, then size it at the current price."""
        with session_scope(self.rt.session_factory) as s:
            row, run = _load(s, workspace_id, suggestion_id)
            p = Preview(Side(row.side))
            conn = default_connection(s, workspace_id)
            instrument = s.scalars(select(Instrument).where(Instrument.symbol == row.symbol)).first()
            state, symbol, budget = state_of(row, order_of(s, row), now), row.symbol, run.live_budget
            stopped = get_policy(s, workspace_id).emergency_stop
            bought = shares_bought(s, run)
            unsettled = s.scalars(select(Order.id).where(
                Order.origin_ref == run.id, Order.mode == ExecutionMode.LIVE.value,
                Order.status.in_([x.value for x in OrderStatus if x.is_working])).limit(1)).first()
        if state != "open":
            p.blocked = ("This suggestion has expired" if state == "expired"
                         else "This suggestion has already been dealt with")
        elif stopped:
            p.blocked = "The emergency stop is on. Release it first."
        elif conn.mode != ExecutionMode.LIVE.value:
            p.blocked = "Klynt is in paper mode. Switch to live on the Brokers page to send this order."
        elif not is_market_open(now):
            p.blocked = "The market is closed. You can approve this between 9:15 am and 3:30 pm on a trading day."
        elif instrument is None:
            p.blocked = f"{symbol} isn't in your broker's list of stocks"
        if p.blocked:
            return p, conn.id

        broker = self.rt.broker(conn)
        quote = self.execution.fresh_quote(conn.id, workspace_id, symbol)
        in_account = int(next((x.quantity for x in broker.get_positions() if x.symbol == symbol), 0))
        if quote is None or min(quote.bid, quote.ask, quote.last) <= 0:
            p.blocked = f"There is no current price for {symbol}. Try again in a moment."
            return p, conn.id
        tick = instrument.tick_size
        p.last_price = quote.last
        if p.side is Side.BUY:
            p.limit_price = _to_tick(quote.ask * (1 + LIMIT_ROOM), tick, ROUND_CEILING)
            budget, funds = budget or Decimal(0), broker.get_funds().available
            p.quantity = affordable(max(min(budget, funds), Decimal(0)), p.limit_price)
            if not p.quantity:
                short = "the funds in your account" if funds < budget else "this strategy's live budget"
                p.blocked = f"One share costs about ₹{quote.last:,.2f}, more than {short}."
            elif funds < budget:
                p.warnings.append(f"Your account has ₹{funds:,.2f} available, less than the ₹{budget:,.2f} budget.")
            if in_account > 0:
                p.warnings.append(f"Your account already holds {in_account} {symbol}.")
        else:
            p.limit_price = _to_tick(quote.bid * (1 - LIMIT_ROOM), tick, ROUND_FLOOR)
            p.quantity = min(bought, max(in_account, 0))
            if not p.quantity:
                p.blocked = f"Your account no longer holds the {symbol} shares this strategy bought."
            elif p.quantity < bought:
                p.warnings.append(f"This strategy bought {bought}, but your account only holds {in_account}.")
        if unsettled:
            p.warnings.append("An earlier order from this strategy hasn't finished. Check it on the Orders page first.")
        p.value = paise(p.quantity * p.limit_price)
        p.charges = charges(p.value, buy=p.side is Side.BUY) if p.quantity else Decimal(0)
        return p, conn.id


def _to_tick(price: Decimal, tick: Decimal, rounding: str) -> Decimal:
    price = max((price / tick).to_integral_value(rounding) * tick, tick)
    return Decimal(f"{price.normalize():f}")  # 7.98, not the database's 7.98000000


def _load(s: Session, workspace_id: str, suggestion_id: str) -> tuple[OrderSuggestion, StrategyRun]:
    row = s.get(OrderSuggestion, suggestion_id)
    if row is None or row.workspace_id != workspace_id:
        raise OrderError("Suggestion not found", 404)
    return row, s.get(StrategyRun, row.run_id)
