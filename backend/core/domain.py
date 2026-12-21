"""Shared financial domain vocabulary used by the OMS, risk engine, brokers and API."""

import uuid
from decimal import Decimal
from enum import StrEnum


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


class Side(StrEnum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(StrEnum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"  # stop-market: becomes a market order once the trigger price trades
    STOP_LIMIT = "STOP_LIMIT"


class OrderStatus(StrEnum):
    PENDING_RISK = "PENDING_RISK"
    REJECTED = "REJECTED"  # rejected by Klynt risk or by the broker
    SUBMITTING = "SUBMITTING"
    UNKNOWN = "UNKNOWN"  # submission outcome unknown (timeout); must be reconciled, never blindly retried
    OPEN = "OPEN"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    FILLED = "FILLED"
    CANCELLED = "CANCELLED"

    @property
    def is_terminal(self) -> bool:
        return self in (OrderStatus.REJECTED, OrderStatus.FILLED, OrderStatus.CANCELLED)

    @property
    def is_working(self) -> bool:
        return self in (
            OrderStatus.SUBMITTING,
            OrderStatus.UNKNOWN,
            OrderStatus.OPEN,
            OrderStatus.PARTIALLY_FILLED,
        )


class Product(StrEnum):
    """How a live order is held. Paper orders ignore it."""

    DELIVERY = "CNC"  # bought shares go to your demat account
    INTRADAY = "INTRADAY"  # must be closed the same day; the broker squares it off if not


class OrderOrigin(StrEnum):
    """Who originated an order. PRD 8.5: every trade must be attributable."""

    MANUAL = "manual"
    STRATEGY = "strategy"
    AGENT = "agent"
    EXTERNAL = "external"  # placed directly at the broker, discovered during reconciliation

    @property
    def is_automated(self) -> bool:
        return self in (OrderOrigin.STRATEGY, OrderOrigin.AGENT)


class ExecutionMode(StrEnum):
    PAPER = "paper"
    LIVE = "live"


class ActorType(StrEnum):
    USER = "user"
    STRATEGY = "strategy"
    AGENT = "agent"
    SYSTEM = "system"


ZERO = Decimal("0")


def to_decimal(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        # Floats only arrive from external feeds; go through str to avoid binary artefacts.
        return Decimal(str(value))
    return Decimal(value)  # type: ignore[arg-type]
