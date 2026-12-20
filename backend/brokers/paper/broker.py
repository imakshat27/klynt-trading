"""Internal paper broker (PRD 8.4, AUTH-04): simulated execution against the market feed.

Fill model: market orders fill at the touch (ask for buys, bid for sells) plus configurable
slippage. Limit orders fill when marketable, at the better of the touch and the limit. Stop
orders trigger on the last price. `max_fill_quantity` optionally caps each match to simulate
partial fills. No real orders are ever sent anywhere.
"""

import threading
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from backend.brokers.base.adapter import (
    AccountInfo,
    BrokerAdapter,
    BrokerFill,
    BrokerOrder,
    BrokerPosition,
    BrokerRejected,
    BrokerTimeout,
    Capabilities,
    Funds,
    OrderRequest,
)
from backend.brokers.paper.models import (
    PaperAccount,
    PaperFill,
    PaperOrder,
    PaperPosition,
)
from backend.core.database import session_scope, utcnow
from backend.core.domain import ZERO, OrderStatus, OrderType, Side
from backend.market_data.feed import Quote, SimulatedFeed

DEFAULT_STARTING_CASH = Decimal("1000000")
_OPEN = (OrderStatus.OPEN.value, OrderStatus.PARTIALLY_FILLED.value)


def ensure_paper_account(
    session: Session, account_id: str, starting_cash: Decimal = DEFAULT_STARTING_CASH
) -> PaperAccount:
    account = session.get(PaperAccount, account_id)
    if account is None:
        account = PaperAccount(id=account_id, cash=starting_cash, starting_cash=starting_cash)
        session.add(account)
        session.flush()
    return account


class PaperBroker(BrokerAdapter):
    def __init__(
        self,
        session_factory: sessionmaker,
        feed: SimulatedFeed,
        account_id: str,
        *,
        slippage_bps: Decimal = Decimal("5"),
        tick_size: Decimal = Decimal("0.05"),
        allow_short: bool = False,
        max_fill_quantity: Decimal | None = None,
    ) -> None:
        self._sf = session_factory
        self._feed = feed
        self.account_id = account_id
        self.slippage_bps = slippage_bps
        self.tick = tick_size
        self.allow_short = allow_short
        self.max_fill_quantity = max_fill_quantity
        self._connected = False
        # Fault injection for tests: "timeout_before_accept" | "timeout_after_accept"
        self.inject_faults: set[str] = set()
        self._lock = threading.RLock()

    # -- connection ---------------------------------------------------------------------
    def connect(self) -> None:
        with session_scope(self._sf) as s:
            ensure_paper_account(s, self.account_id)
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def is_connected(self) -> bool:
        return self._connected

    def get_capabilities(self) -> Capabilities:
        return Capabilities(order_types=frozenset(OrderType), paper=True)

    def get_account(self) -> AccountInfo:
        return AccountInfo(account_id=self.account_id, name="Klynt paper account", paper=True)

    # -- reads --------------------------------------------------------------------------
    def get_quote(self, symbol: str) -> Quote | None:
        return self._feed.get_quote(symbol)

    def get_funds(self) -> Funds:
        with session_scope(self._sf) as s:
            account = s.get(PaperAccount, self.account_id)
            if account is None:
                raise BrokerRejected("Paper account not initialised")
            blocked = self._blocked_cash(s)
            return Funds(cash=account.cash, available=account.cash - blocked, blocked=blocked)

    def get_positions(self) -> list[BrokerPosition]:
        with session_scope(self._sf) as s:
            rows = s.scalars(
                select(PaperPosition).where(PaperPosition.account_id == self.account_id)
            ).all()
            return [
                BrokerPosition(r.symbol, r.exchange, r.quantity, r.average_price, r.realized_pnl)
                for r in rows
            ]

    def get_orders(self) -> list[BrokerOrder]:
        with session_scope(self._sf) as s:
            rows = s.scalars(
                select(PaperOrder)
                .where(PaperOrder.account_id == self.account_id)
                .order_by(PaperOrder.created_at)
            ).all()
            return [self._to_broker_order(s, r) for r in rows]

    def get_order_by_client_id(self, client_order_id: str) -> BrokerOrder | None:
        with session_scope(self._sf) as s:
            row = s.scalars(
                select(PaperOrder).where(
                    PaperOrder.account_id == self.account_id,
                    PaperOrder.client_order_id == client_order_id,
                )
            ).first()
            return self._to_broker_order(s, row) if row else None

    # -- writes -------------------------------------------------------------------------
    def place_order(self, order: OrderRequest) -> BrokerOrder:
        if "timeout_before_accept" in self.inject_faults:
            self.inject_faults.discard("timeout_before_accept")
            raise BrokerTimeout("Simulated timeout before the order reached the broker")
        with self._lock, session_scope(self._sf) as s:
            existing = s.scalars(
                select(PaperOrder).where(
                    PaperOrder.account_id == self.account_id,
                    PaperOrder.client_order_id == order.client_order_id,
                )
            ).first()
            if existing is not None:  # idempotent on client_order_id
                return self._to_broker_order(s, existing)

            row = PaperOrder(
                account_id=self.account_id,
                client_order_id=order.client_order_id,
                symbol=order.symbol,
                exchange=order.exchange,
                side=order.side.value,
                order_type=order.order_type.value,
                quantity=order.quantity,
                limit_price=order.limit_price,
                trigger_price=order.trigger_price,
                status=OrderStatus.OPEN.value,
            )
            reason = self._validate(s, row)
            if reason:
                row.status = OrderStatus.REJECTED.value
                row.rejection_reason = reason
            s.add(row)
            s.flush()
            if row.status == OrderStatus.OPEN.value:
                quote = self._feed.get_quote(row.symbol)
                if quote is not None:
                    self._match(s, row, quote)
            result = self._to_broker_order(s, row)
        if "timeout_after_accept" in self.inject_faults:
            self.inject_faults.discard("timeout_after_accept")
            raise BrokerTimeout("Simulated timeout after the broker accepted the order")
        return result

    def modify_order(
        self,
        broker_order_id: str,
        *,
        quantity: Decimal | None = None,
        limit_price: Decimal | None = None,
        trigger_price: Decimal | None = None,
    ) -> BrokerOrder:
        with self._lock, session_scope(self._sf) as s:
            row = self._get_own(s, broker_order_id)
            if row.status not in _OPEN:
                raise BrokerRejected(f"Order is {row.status} and cannot be modified")
            if quantity is not None:
                if quantity < row.filled_quantity or quantity <= 0:
                    raise BrokerRejected("Quantity cannot be below the filled quantity")
                row.quantity = quantity
            if limit_price is not None:
                row.limit_price = limit_price
            if trigger_price is not None:
                row.trigger_price = trigger_price
            if row.filled_quantity >= row.quantity:
                row.status = OrderStatus.FILLED.value
            else:
                quote = self._feed.get_quote(row.symbol)
                if quote is not None:
                    self._match(s, row, quote)
            return self._to_broker_order(s, row)

    def cancel_order(self, broker_order_id: str) -> BrokerOrder:
        with self._lock, session_scope(self._sf) as s:
            row = self._get_own(s, broker_order_id)
            if row.status not in _OPEN:
                raise BrokerRejected(f"Order is {row.status} and cannot be cancelled")
            row.status = OrderStatus.CANCELLED.value
            return self._to_broker_order(s, row)

    def match_open_orders(self) -> int:
        """Match resting orders against current quotes. Returns the number of fills."""
        fills = 0
        with self._lock, session_scope(self._sf) as s:
            rows = s.scalars(
                select(PaperOrder)
                .where(PaperOrder.account_id == self.account_id, PaperOrder.status.in_(_OPEN))
                .order_by(PaperOrder.created_at)
            ).all()
            for row in rows:
                quote = self._feed.get_quote(row.symbol)
                if quote is not None and self._match(s, row, quote):
                    fills += 1
        return fills

    # -- internals ----------------------------------------------------------------------
    def _get_own(self, s: Session, broker_order_id: str) -> PaperOrder:
        row = s.get(PaperOrder, broker_order_id)
        if row is None or row.account_id != self.account_id:
            raise BrokerRejected("Unknown order")
        return row

    def _validate(self, s: Session, row: PaperOrder) -> str | None:
        if row.quantity <= 0:
            return "Quantity must be positive"
        if row.quantity != row.quantity.to_integral_value():
            return "Fractional quantities are not supported"
        otype = OrderType(row.order_type)
        if otype in (OrderType.LIMIT, OrderType.STOP_LIMIT) and not row.limit_price:
            return "Limit price required"
        if otype in (OrderType.STOP, OrderType.STOP_LIMIT) and not row.trigger_price:
            return "Trigger price required"
        for price in (row.limit_price, row.trigger_price):
            if price is not None and (price <= 0 or (price / self.tick) % 1 != 0):
                return f"Price {price} is not a positive multiple of tick size {self.tick}"
        quote = self._feed.get_quote(row.symbol)
        if quote is None:
            return f"Unknown instrument {row.symbol}"
        if row.side == Side.BUY.value:
            est = row.quantity * (row.limit_price or quote.ask * (1 + self.slippage_bps / 10000))
            account = s.get(PaperAccount, self.account_id)
            if est > account.cash - self._blocked_cash(s):
                return "Insufficient funds"
        elif not self.allow_short:
            pos = s.get(PaperPosition, (self.account_id, row.symbol))
            held = pos.quantity if pos else ZERO
            pending = sum(
                (o.quantity - o.filled_quantity for o in self._open_orders(s, row.symbol, "SELL")),
                ZERO,
            )
            if row.quantity > held - pending:
                return "Insufficient holdings (short selling is disabled)"
        return None

    def _open_orders(self, s: Session, symbol: str | None, side: str) -> list[PaperOrder]:
        q = select(PaperOrder).where(
            PaperOrder.account_id == self.account_id,
            PaperOrder.status.in_(_OPEN),
            PaperOrder.side == side,
        )
        if symbol:
            q = q.where(PaperOrder.symbol == symbol)
        return list(s.scalars(q))

    def _blocked_cash(self, s: Session) -> Decimal:
        total = ZERO
        for o in self._open_orders(s, None, "BUY"):
            price = o.limit_price
            if price is None:
                quote = self._feed.get_quote(o.symbol)
                price = quote.ask if quote else ZERO
            total += (o.quantity - o.filled_quantity) * price
        return total

    def _round(self, price: Decimal) -> Decimal:
        return ((price / self.tick).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * self.tick).quantize(
            self.tick
        )

    def _match(self, s: Session, row: PaperOrder, quote: Quote) -> bool:
        otype = OrderType(row.order_type)
        buy = row.side == Side.BUY.value
        if otype in (OrderType.STOP, OrderType.STOP_LIMIT) and not row.triggered:
            hit = quote.last >= row.trigger_price if buy else quote.last <= row.trigger_price
            if not hit:
                return False
            row.triggered = True
        slip = self.slippage_bps / 10000
        if otype in (OrderType.MARKET, OrderType.STOP):
            price = self._round(quote.ask * (1 + slip) if buy else quote.bid * (1 - slip))
        else:
            limit = row.limit_price
            if buy and quote.ask <= limit:
                price = min(quote.ask, limit)
            elif not buy and quote.bid >= limit:
                price = max(quote.bid, limit)
            else:
                return False
        remaining = row.quantity - row.filled_quantity
        qty = min(remaining, self.max_fill_quantity) if self.max_fill_quantity else remaining
        if buy:
            account = s.get(PaperAccount, self.account_id)
            if qty * price > account.cash:
                row.status = OrderStatus.REJECTED.value if row.filled_quantity == 0 else row.status
                row.rejection_reason = "Insufficient funds at execution"
                return False
        self._apply_fill(s, row, qty, price)
        return True

    def _apply_fill(self, s: Session, row: PaperOrder, qty: Decimal, price: Decimal) -> None:
        now = utcnow()
        s.add(PaperFill(order_id=row.id, quantity=qty, price=price, executed_at=now))
        prev_value = (row.average_price or ZERO) * row.filled_quantity
        row.filled_quantity += qty
        row.average_price = (prev_value + qty * price) / row.filled_quantity
        row.status = (
            OrderStatus.FILLED.value
            if row.filled_quantity >= row.quantity
            else OrderStatus.PARTIALLY_FILLED.value
        )

        account = s.get(PaperAccount, self.account_id)
        signed = qty if row.side == Side.BUY.value else -qty
        account.cash -= signed * price

        pos = s.get(PaperPosition, (self.account_id, row.symbol))
        if pos is None:
            pos = PaperPosition(
                account_id=self.account_id,
                symbol=row.symbol,
                exchange=row.exchange,
                quantity=ZERO,
                average_price=ZERO,
                realized_pnl=ZERO,
            )
            s.add(pos)
        q0 = pos.quantity
        if q0 == 0 or (q0 > 0) == (signed > 0):
            pos.average_price = (abs(q0) * pos.average_price + qty * price) / (abs(q0) + qty)
            pos.quantity = q0 + signed
        else:
            closing = min(abs(q0), qty)
            direction = 1 if q0 > 0 else -1
            pos.realized_pnl += (price - pos.average_price) * closing * direction
            pos.quantity = q0 + signed
            if pos.quantity == 0:
                pos.average_price = ZERO
            elif (pos.quantity > 0) != (q0 > 0):  # flipped through zero
                pos.average_price = price
        s.flush()

    def _to_broker_order(self, s: Session, row: PaperOrder) -> BrokerOrder:
        fills = s.scalars(
            select(PaperFill).where(PaperFill.order_id == row.id).order_by(PaperFill.executed_at)
        ).all()
        return BrokerOrder(
            broker_order_id=row.id,
            client_order_id=row.client_order_id,
            symbol=row.symbol,
            exchange=row.exchange,
            side=Side(row.side),
            order_type=OrderType(row.order_type),
            quantity=row.quantity,
            limit_price=row.limit_price,
            trigger_price=row.trigger_price,
            status=OrderStatus(row.status),
            filled_quantity=row.filled_quantity,
            average_price=row.average_price,
            rejection_reason=row.rejection_reason,
            fills=tuple(BrokerFill(f.id, f.quantity, f.price, f.executed_at) for f in fills),
        )
