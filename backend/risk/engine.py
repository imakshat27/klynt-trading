"""Deterministic pre-trade risk engine (PRD 16).

`evaluate` is a pure function of its inputs: the order, the policy and a snapshot of market and
account state gathered by the execution service. It never calls an LLM, a strategy or a broker.
Every rule runs, so a rejection lists every reason, not just the first.

Risk-reducing orders (closing or shrinking a position) are still subject to sanity checks, but
are exempt from exposure and daily-loss limits so a user can always get flatter.
"""

from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from decimal import Decimal

from backend.core.domain import OrderOrigin, OrderType, Side
from backend.market_data.feed import Quote

IST = timezone(timedelta(hours=5, minutes=30))
NSE_OPEN, NSE_CLOSE = time(9, 15), time(15, 30)


@dataclass(frozen=True)
class PolicySnapshot:
    max_order_quantity: Decimal
    max_order_value: Decimal
    max_position_value: Decimal
    max_daily_loss: Decimal
    max_orders_per_day: int
    max_orders_per_minute: int
    max_price_deviation_pct: Decimal
    max_quote_age_seconds: int
    allowed_symbols: tuple[str, ...] = ()
    blocked_symbols: tuple[str, ...] = ()
    enforce_market_hours: bool = False
    emergency_stop: bool = False

    @classmethod
    def from_row(cls, row) -> "PolicySnapshot":
        return cls(
            max_order_quantity=row.max_order_quantity,
            max_order_value=row.max_order_value,
            max_position_value=row.max_position_value,
            max_daily_loss=row.max_daily_loss,
            max_orders_per_day=row.max_orders_per_day,
            max_orders_per_minute=row.max_orders_per_minute,
            max_price_deviation_pct=row.max_price_deviation_pct,
            max_quote_age_seconds=row.max_quote_age_seconds,
            allowed_symbols=tuple(row.allowed_symbols or ()),
            blocked_symbols=tuple(row.blocked_symbols or ()),
            enforce_market_hours=row.enforce_market_hours,
            emergency_stop=row.emergency_stop,
        )


@dataclass(frozen=True)
class ProposedOrder:
    symbol: str
    side: Side
    order_type: OrderType
    quantity: Decimal
    origin: OrderOrigin
    limit_price: Decimal | None = None
    trigger_price: Decimal | None = None


@dataclass(frozen=True)
class RiskContext:
    now: datetime
    quote: Quote | None
    position_quantity: Decimal  # signed
    available_funds: Decimal
    orders_today: int
    orders_last_minute: int
    daily_pnl: Decimal  # negative = loss; includes unrealized
    duplicate_of: str | None = None  # id of a matching recent working order, if any
    lot_size: Decimal = Decimal("1")
    tick_size: Decimal = Decimal("0.05")
    # Remaining capital for the originating strategy/agent (RISK-05); None = not applicable.
    allocation_remaining: Decimal | None = None


@dataclass(frozen=True)
class Violation:
    rule: str
    detail: str


@dataclass
class RiskDecision:
    violations: list[Violation] = field(default_factory=list)
    reference_price: Decimal | None = None
    order_value: Decimal | None = None
    risk_reducing: bool = False

    @property
    def passed(self) -> bool:
        return not self.violations

    def as_dict(self) -> dict:
        return {
            "passed": self.passed,
            "risk_reducing": self.risk_reducing,
            "reference_price": str(self.reference_price) if self.reference_price else None,
            "order_value": str(self.order_value) if self.order_value else None,
            "violations": [{"rule": v.rule, "detail": v.detail} for v in self.violations],
        }


def is_market_open(now: datetime) -> bool:
    """NSE cash session, Mon–Fri 09:15–15:30 IST. Exchange holidays are not modelled yet."""
    local = now.astimezone(IST)
    return local.weekday() < 5 and NSE_OPEN <= local.time() <= NSE_CLOSE


def evaluate(order: ProposedOrder, policy: PolicySnapshot, ctx: RiskContext) -> RiskDecision:
    d = RiskDecision()
    v = d.violations.append
    automated = order.origin.is_automated

    signed = order.quantity if order.side == Side.BUY else -order.quantity
    pos = ctx.position_quantity
    projected = pos + signed
    d.risk_reducing = pos != 0 and abs(projected) < abs(pos) and (projected == 0 or (projected > 0) == (pos > 0))

    # Global account policy --------------------------------------------------------------
    if policy.emergency_stop and automated:
        v(Violation("emergency_stop", "Emergency stop is active; automated orders are blocked"))
    if not d.risk_reducing and -ctx.daily_pnl >= policy.max_daily_loss > 0:
        v(Violation(
            "max_daily_loss",
            f"Daily loss {-ctx.daily_pnl:.2f} reached limit {policy.max_daily_loss}; "
            "only risk-reducing orders are allowed",
        ))
    if ctx.orders_today >= policy.max_orders_per_day:
        v(Violation("max_orders_per_day", f"{ctx.orders_today} orders today (limit {policy.max_orders_per_day})"))
    if ctx.orders_last_minute >= policy.max_orders_per_minute:
        v(Violation("max_order_frequency", f"Order rate limit of {policy.max_orders_per_minute}/min reached"))

    # Market / instrument restrictions ----------------------------------------------------
    if policy.allowed_symbols and order.symbol not in policy.allowed_symbols:
        v(Violation("instrument_allowlist", f"{order.symbol} is not on the allowlist"))
    if order.symbol in policy.blocked_symbols:
        v(Violation("instrument_blocklist", f"{order.symbol} is blocked"))
    if policy.enforce_market_hours and not is_market_open(ctx.now):
        v(Violation("market_session", "Market is closed"))

    # Individual order validation ---------------------------------------------------------
    if order.quantity <= 0:
        v(Violation("quantity", "Quantity must be positive"))
    elif (order.quantity % ctx.lot_size) != 0:
        v(Violation("quantity", f"Quantity must be a multiple of lot size {ctx.lot_size}"))
    if order.quantity > policy.max_order_quantity:
        v(Violation("max_order_quantity", f"Quantity {order.quantity} exceeds {policy.max_order_quantity}"))

    needs_limit = order.order_type in (OrderType.LIMIT, OrderType.STOP_LIMIT)
    needs_trigger = order.order_type in (OrderType.STOP, OrderType.STOP_LIMIT)
    if needs_limit and order.limit_price is None:
        v(Violation("price", "Limit price is required"))
    if not needs_limit and order.limit_price is not None:
        v(Violation("price", f"{order.order_type} orders do not take a limit price"))
    if needs_trigger and order.trigger_price is None:
        v(Violation("price", "Trigger price is required"))
    for label, price in (("limit", order.limit_price), ("trigger", order.trigger_price)):
        if price is not None and (price <= 0 or (price % ctx.tick_size) != 0):
            v(Violation("price", f"The {label} price must be a positive multiple of {ctx.tick_size}"))

    quote = ctx.quote
    if quote is None:
        v(Violation("market_data", f"No market data for {order.symbol}"))
        return d
    age = quote.age_seconds(ctx.now)
    if age > policy.max_quote_age_seconds:
        v(Violation("stale_market_data", f"Quote is {age:.0f}s old (limit {policy.max_quote_age_seconds}s)"))

    touch = quote.ask if order.side == Side.BUY else quote.bid
    ref = order.limit_price or order.trigger_price or touch
    d.reference_price = ref
    value = order.quantity * max(ref, touch) if order.side == Side.BUY else order.quantity * ref
    d.order_value = value

    for label, price in (("limit", order.limit_price), ("trigger", order.trigger_price)):
        if price is not None and quote.last > 0:
            deviation = abs(price - quote.last) / quote.last * 100
            if deviation > policy.max_price_deviation_pct:
                v(Violation("price_deviation", f"The {label} price is {deviation:.2f}% from last {quote.last}"))

    if value > policy.max_order_value:
        v(Violation("max_order_value", f"Order value {value:.2f} exceeds {policy.max_order_value}"))
    if not d.risk_reducing:
        exposure = abs(projected) * quote.last
        if exposure > policy.max_position_value:
            v(Violation("max_position_exposure", f"Projected position {exposure:.2f} exceeds {policy.max_position_value}"))
    if order.side == Side.BUY and not (d.risk_reducing and pos < 0) and value > ctx.available_funds:
        v(Violation("insufficient_funds", f"Order value ₹{value:,.2f} is more than your available funds, ₹{ctx.available_funds:,.2f}"))
    if ctx.allocation_remaining is not None and not d.risk_reducing and value > ctx.allocation_remaining:
        v(Violation("capital_allocation", f"Order value exceeds remaining allocation {ctx.allocation_remaining}"))
    if ctx.duplicate_of:
        v(Violation("duplicate_order", f"Matches recent working order {ctx.duplicate_of}"))
    return d
