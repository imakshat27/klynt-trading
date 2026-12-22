"""Core relational schema (PRD section 20). Later phases add strategy, agent and AI tables."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.database import Base, Money, UTCDateTime, utcnow
from backend.core.domain import new_id


def _id(prefix: str):
    return mapped_column(String(40), primary_key=True, default=lambda: new_id(prefix))


def _created():
    return mapped_column(UTCDateTime(), default=utcnow, nullable=False)


# --- Identity -----------------------------------------------------------------------------


class Workspace(Base):
    __tablename__ = "workspaces"

    id: Mapped[str] = _id("ws")
    name: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = _created()


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = _id("usr")
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id: Mapped[str] = _id("ses")
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


# --- Brokers & instruments ----------------------------------------------------------------


class BrokerConnection(Base):
    __tablename__ = "broker_connections"

    id: Mapped[str] = _id("brk")
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    broker: Mapped[str] = mapped_column(String(40))  # "paper", "zerodha", ...
    mode: Mapped[str] = mapped_column(String(10))  # ExecutionMode
    label: Mapped[str] = mapped_column(String(120))
    # Fernet ciphertext; never returned by the API and never passed to strategies or agents.
    encrypted_credentials: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="connected")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _created()


class Instrument(Base):
    __tablename__ = "instruments"
    __table_args__ = (UniqueConstraint("exchange", "symbol"),)

    id: Mapped[str] = _id("ins")
    symbol: Mapped[str] = mapped_column(String(40), index=True)
    exchange: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    segment: Mapped[str] = mapped_column(String(20), default="EQ")
    sector: Mapped[str | None] = mapped_column(String(80), nullable=True)
    tick_size: Mapped[Decimal] = mapped_column(Money, default=Decimal("0.05"))
    lot_size: Mapped[Decimal] = mapped_column(Money, default=Decimal("1"))
    currency: Mapped[str] = mapped_column(String(3), default="INR")


class Watchlist(Base):
    __tablename__ = "watchlists"

    id: Mapped[str] = _id("wl")
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    symbols: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = _created()


# --- Order management ---------------------------------------------------------------------


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[str] = _id("ord")
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    connection_id: Mapped[str] = mapped_column(ForeignKey("broker_connections.id"), index=True)
    # Idempotency key sent to the broker. A retry with the same key never creates a second order.
    client_order_id: Mapped[str] = mapped_column(String(64), unique=True)
    mode: Mapped[str] = mapped_column(String(10))
    origin: Mapped[str] = mapped_column(String(20))
    origin_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    correlation_id: Mapped[str] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(40))
    exchange: Mapped[str] = mapped_column(String(20))
    side: Mapped[str] = mapped_column(String(4))
    order_type: Mapped[str] = mapped_column(String(12))
    quantity: Mapped[Decimal] = mapped_column(Money)
    limit_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    trigger_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    product: Mapped[str | None] = mapped_column(String(12), nullable=True)  # live orders: CNC or INTRADAY
    status: Mapped[str] = mapped_column(String(20), index=True)
    broker_order_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    filled_quantity: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    average_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class Execution(Base):
    __tablename__ = "executions"

    id: Mapped[str] = _id("exe")
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    broker_execution_id: Mapped[str] = mapped_column(String(80), unique=True)
    symbol: Mapped[str] = mapped_column(String(40))
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[Decimal] = mapped_column(Money)
    price: Mapped[Decimal] = mapped_column(Money)
    executed_at: Mapped[datetime] = mapped_column(UTCDateTime())


# --- Risk ---------------------------------------------------------------------------------


class RiskPolicy(Base):
    """Global account policy (PRD 16.1). One row per workspace."""

    __tablename__ = "risk_policies"

    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    max_order_quantity: Mapped[Decimal] = mapped_column(Money, default=Decimal("1000"))
    max_order_value: Mapped[Decimal] = mapped_column(Money, default=Decimal("100000"))
    max_position_value: Mapped[Decimal] = mapped_column(Money, default=Decimal("250000"))
    max_daily_loss: Mapped[Decimal] = mapped_column(Money, default=Decimal("10000"))
    max_orders_per_day: Mapped[int] = mapped_column(Integer, default=100)
    max_orders_per_minute: Mapped[int] = mapped_column(Integer, default=10)
    max_price_deviation_pct: Mapped[Decimal] = mapped_column(Money, default=Decimal("5"))
    max_quote_age_seconds: Mapped[int] = mapped_column(Integer, default=30)
    duplicate_window_seconds: Mapped[int] = mapped_column(Integer, default=5)
    allowed_symbols: Mapped[list] = mapped_column(JSON, default=list)  # empty = all allowed
    blocked_symbols: Mapped[list] = mapped_column(JSON, default=list)
    enforce_market_hours: Mapped[bool] = mapped_column(Boolean, default=False)
    emergency_stop: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class RiskViolation(Base):
    __tablename__ = "risk_violations"

    id: Mapped[str] = _id("rv")
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), index=True)
    rule: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


# --- Events & audit -----------------------------------------------------------------------


class OutboxEvent(Base):
    """Transactional outbox (PRD 21.3): written in the same transaction as the state change."""

    __tablename__ = "outbox_events"
    __table_args__ = (Index("ix_outbox_unpublished", "published_at", "created_at"),)

    id: Mapped[str] = _id("evt")
    event_type: Mapped[str] = mapped_column(String(80))
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    workspace_id: Mapped[str] = mapped_column(String(40))
    correlation_id: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = _created()
    published_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class AuditEvent(Base):
    """Hash-chained audit trail (PRD 18, SEC-14): each row commits to the previous row's hash."""

    __tablename__ = "audit_events"

    seq: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(40), unique=True, default=lambda: new_id("aud"))
    workspace_id: Mapped[str] = mapped_column(String(40), index=True)
    occurred_at: Mapped[datetime] = _created()
    actor_type: Mapped[str] = mapped_column(String(20))
    actor_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    details: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class DailyEquity(Base):
    """Opening equity per trading day, the baseline for the daily-loss limit (RISK-04)."""

    __tablename__ = "daily_equity"

    connection_id: Mapped[str] = mapped_column(ForeignKey("broker_connections.id"), primary_key=True)
    trading_date: Mapped[str] = mapped_column(String(10), primary_key=True)  # exchange-local date
    opening_equity: Mapped[Decimal] = mapped_column(Money)
    recorded_at: Mapped[datetime] = _created()


class BrokerApiUsage(Base):
    """Requests made to a broker's rate-limited APIs per trading day, so a daily allowance
    (FYERS: 5,000 market-data requests) survives restarts and redeploys."""

    __tablename__ = "broker_api_usage"

    connection_id: Mapped[str] = mapped_column(ForeignKey("broker_connections.id", ondelete="CASCADE"),
                                               primary_key=True)
    trading_date: Mapped[str] = mapped_column(String(10), primary_key=True)  # exchange-local date
    bucket: Mapped[str] = mapped_column(String(20), primary_key=True)  # e.g. "data"
    used: Mapped[int] = mapped_column(Integer, default=0)


# --- Price history (Phase 2: backtesting) --------------------------------------------------


class DailyBar(Base):
    """One trading day of one stock: open, high, low, close and volume, from NSE's bhavcopy."""

    __tablename__ = "daily_bars"

    exchange: Mapped[str] = mapped_column(String(8), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), primary_key=True)
    trading_date: Mapped[str] = mapped_column(String(10), primary_key=True, index=True)  # 2026-12-18
    open: Mapped[Decimal] = mapped_column(Money)
    high: Mapped[Decimal] = mapped_column(Money)
    low: Mapped[Decimal] = mapped_column(Money)
    close: Mapped[Decimal] = mapped_column(Money)
    volume: Mapped[int] = mapped_column(BigInteger, default=0)


class PriceHistoryDay(Base):
    """Which days' files have been fetched, so an import never downloads the same day twice."""

    __tablename__ = "price_history_days"

    trading_date: Mapped[str] = mapped_column(String(10), primary_key=True)
    status: Mapped[str] = mapped_column(String(12))  # imported | no_trading | failed
    rows: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    fetched_at: Mapped[datetime] = _created()


class Backtest(Base):
    """One finished backtest. The settings and strategy version are kept with the result, so an
    old result can always be explained and run again."""

    __tablename__ = "backtests"

    id: Mapped[str] = _id("bt")
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    created_at: Mapped[datetime] = _created()
    strategy: Mapped[str] = mapped_column(String(40))
    strategy_version: Mapped[int] = mapped_column(Integer)
    params: Mapped[dict] = mapped_column(JSON)
    symbol: Mapped[str] = mapped_column(String(40))
    start_date: Mapped[str] = mapped_column(String(10))
    end_date: Mapped[str] = mapped_column(String(10))
    capital: Mapped[Decimal] = mapped_column(Money)
    slippage_pct: Mapped[Decimal] = mapped_column(Money)
    summary: Mapped[dict] = mapped_column(JSON)  # the headline numbers, for the list
    detail: Mapped[dict] = mapped_column(JSON)  # daily curve, trades, adjustments and warnings


# --- Strategies running on paper (Phase 2) -------------------------------------------------


class StrategyRun(Base):
    """A strategy trading pretend money at real daily prices. Everything needed to carry on is
    here, saved with each finished day, so a restart loses nothing."""

    __tablename__ = "strategy_runs"

    id: Mapped[str] = _id("run")
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    created_at: Mapped[datetime] = _created()
    strategy: Mapped[str] = mapped_column(String(40))
    strategy_version: Mapped[int] = mapped_column(Integer)
    params: Mapped[dict] = mapped_column(JSON)
    symbol: Mapped[str] = mapped_column(String(40))
    capital: Mapped[Decimal] = mapped_column(Money)
    slippage_pct: Mapped[Decimal] = mapped_column(Money)
    status: Mapped[str] = mapped_column(String(12), index=True)  # running | paused | stopping | stopped
    # [{"from": "2026-12-23", "active": true}, ...]: whether it trades on a given day. Days are
    # processed in the evening, so a pause must not reach back to a morning already traded.
    schedule: Mapped[list] = mapped_column(JSON)
    stop_from: Mapped[str | None] = mapped_column(String(10), nullable=True)
    prices_from: Mapped[str] = mapped_column(String(10))  # first day the indicators are fed
    last_day: Mapped[str] = mapped_column(String(10))  # last market day processed
    last_price_day: Mapped[str] = mapped_column(String(10))  # last day this stock traded
    last_close: Mapped[Decimal] = mapped_column(Money)
    equity: Mapped[Decimal] = mapped_column(Money)
    benchmark: Mapped[Decimal] = mapped_column(Money)
    book: Mapped[dict] = mapped_column(JSON)  # cash, position, waiting order, buy-and-hold shares
    problem: Mapped[str | None] = mapped_column(Text, nullable=True)  # why it isn't moving forward
    # Real money it may suggest spending on each purchase. None: it stays on paper only.
    live_budget: Mapped[Decimal | None] = mapped_column(Money, nullable=True)


class StrategyRunDay(Base):
    """One finished day of a run: what it was worth, what the strategy answered, and why. The
    primary key means a day can never be processed twice."""

    __tablename__ = "strategy_run_days"

    run_id: Mapped[str] = mapped_column(ForeignKey("strategy_runs.id", ondelete="CASCADE"), primary_key=True)
    trading_date: Mapped[str] = mapped_column(String(10), primary_key=True)
    close: Mapped[Decimal] = mapped_column(Money)
    equity: Mapped[Decimal] = mapped_column(Money)
    benchmark: Mapped[Decimal] = mapped_column(Money)
    signal: Mapped[str] = mapped_column(String(4))
    note: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean)


class StrategyRunEvent(Base):
    """Something that happened to a run: a trade, an order that couldn't fill, a pause, a split."""

    __tablename__ = "strategy_run_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("strategy_runs.id", ondelete="CASCADE"), index=True)
    trading_date: Mapped[str] = mapped_column(String(10))
    created_at: Mapped[datetime] = _created()
    kind: Mapped[str] = mapped_column(String(16))
    quantity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    charges: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    pnl: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    detail: Mapped[str] = mapped_column(Text, default="")


class OrderSuggestion(Base):
    """A real order a strategy would like to place. It does nothing until the user approves it, and
    lapses at the market close of `expires_on`. The order's own progress is in `orders`, found by
    client_order_id."""

    __tablename__ = "order_suggestions"
    __table_args__ = (UniqueConstraint("run_id", "signal_date"),)

    id: Mapped[str] = _id("sug")
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("strategy_runs.id", ondelete="CASCADE"))
    created_at: Mapped[datetime] = _created()
    symbol: Mapped[str] = mapped_column(String(40))
    side: Mapped[str] = mapped_column(String(4))
    signal_date: Mapped[str] = mapped_column(String(10))  # the close it was decided on
    close: Mapped[Decimal] = mapped_column(Money)  # that day's closing price
    expires_on: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(12))  # pending | sent | dismissed | withdrawn
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    client_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
