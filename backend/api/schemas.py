"""API request/response shapes. Decimals are serialised as JSON strings to avoid float loss."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_serializer

from backend.core.domain import OrderOrigin, OrderType, Product, Side

PositiveDecimal = Annotated[Decimal, Field(gt=0, max_digits=20, decimal_places=8)]


def _fmt(value: Decimal | None) -> str | None:
    if value is None:
        return None
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


class DecimalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    @field_serializer("*", when_used="json")
    def _decimals(self, value):
        if isinstance(value, Decimal):
            return _fmt(value)
        return value


# --- auth ---------------------------------------------------------------------------------


class SetupRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=10, max_length=256)]
    workspace_name: Annotated[str, Field(min_length=1, max_length=120)] = "My workspace"
    paper_starting_cash: PositiveDecimal = Decimal("1000000")
    setup_token: Annotated[str, Field(max_length=256)] | None = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(max_length=256)]


class TokenResponse(BaseModel):
    token: str
    expires_at: datetime
    user_id: str
    workspace_id: str


class MeResponse(BaseModel):
    user_id: str
    email: str
    workspace_id: str
    is_admin: bool


# --- market -------------------------------------------------------------------------------


class InstrumentOut(DecimalOut):
    id: str
    symbol: str
    exchange: str
    name: str
    segment: str
    sector: str | None
    tick_size: Decimal
    lot_size: Decimal
    currency: str


class QuoteOut(DecimalOut):
    symbol: str
    last: Decimal
    bid: Decimal
    ask: Decimal
    timestamp: datetime
    simulated: bool
    prev_close: Decimal | None = None


class CandleOut(DecimalOut):
    start: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal


class WatchlistIn(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=120)]
    symbols: list[Annotated[str, Field(min_length=1, max_length=40)]] = []


class WatchlistOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    symbols: list[str]


# --- orders -------------------------------------------------------------------------------


class OrderIn(BaseModel):
    symbol: Annotated[str, Field(min_length=1, max_length=40)]
    side: Side
    order_type: OrderType
    quantity: PositiveDecimal
    limit_price: PositiveDecimal | None = None
    trigger_price: PositiveDecimal | None = None
    client_order_id: Annotated[str, Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")] | None = None
    connection_id: str | None = None
    product: Product = Product.DELIVERY  # used by live orders; paper ignores it


class OrderModify(BaseModel):
    quantity: PositiveDecimal | None = None
    limit_price: PositiveDecimal | None = None
    trigger_price: PositiveDecimal | None = None


class OrderOut(DecimalOut):
    id: str
    client_order_id: str
    connection_id: str
    mode: str
    origin: OrderOrigin
    origin_ref: str | None
    symbol: str
    exchange: str
    side: Side
    order_type: OrderType
    quantity: Decimal
    limit_price: Decimal | None
    trigger_price: Decimal | None
    product: str | None = None
    status: str
    broker_order_id: str | None
    filled_quantity: Decimal
    average_price: Decimal | None
    rejection_reason: str | None
    created_at: datetime
    updated_at: datetime


class ExecutionOut(DecimalOut):
    id: str
    order_id: str
    symbol: str
    side: Side
    quantity: Decimal
    price: Decimal
    executed_at: datetime


# --- portfolio ----------------------------------------------------------------------------


class PositionOut(DecimalOut):
    symbol: str
    exchange: str
    quantity: Decimal
    average_price: Decimal
    last_price: Decimal | None
    market_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal


class PortfolioOut(DecimalOut):
    connection_id: str
    mode: str
    cash: Decimal
    available_funds: Decimal
    blocked_funds: Decimal
    positions_value: Decimal
    equity: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    opening_equity: Decimal
    day_pnl: Decimal
    positions: list[PositionOut]
    as_of: datetime


# --- risk ---------------------------------------------------------------------------------


class RiskPolicyOut(DecimalOut):
    max_order_quantity: Decimal
    max_order_value: Decimal
    max_position_value: Decimal
    max_daily_loss: Decimal
    max_orders_per_day: int
    max_orders_per_minute: int
    max_price_deviation_pct: Decimal
    max_quote_age_seconds: int
    duplicate_window_seconds: int
    allowed_symbols: list[str]
    blocked_symbols: list[str]
    enforce_market_hours: bool
    emergency_stop: bool


class RiskPolicyUpdate(BaseModel):
    """Emergency stop is not editable here; use the dedicated endpoint so it is audited."""

    max_order_quantity: PositiveDecimal | None = None
    max_order_value: PositiveDecimal | None = None
    max_position_value: PositiveDecimal | None = None
    max_daily_loss: PositiveDecimal | None = None
    max_orders_per_day: Annotated[int, Field(gt=0, le=100_000)] | None = None
    max_orders_per_minute: Annotated[int, Field(gt=0, le=10_000)] | None = None
    max_price_deviation_pct: Annotated[Decimal, Field(gt=0, le=100)] | None = None
    max_quote_age_seconds: Annotated[int, Field(gt=0, le=3600)] | None = None
    duplicate_window_seconds: Annotated[int, Field(ge=0, le=3600)] | None = None
    allowed_symbols: list[str] | None = None
    blocked_symbols: list[str] | None = None
    enforce_market_hours: bool | None = None


class EmergencyStopIn(BaseModel):
    engaged: bool = True


class RiskViolationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    order_id: str
    rule: str
    detail: str
    created_at: datetime


# --- audit / system -----------------------------------------------------------------------


class AuditEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    seq: int
    id: str
    occurred_at: datetime
    actor_type: str
    actor_id: str | None
    action: str
    correlation_id: str | None
    details: dict
