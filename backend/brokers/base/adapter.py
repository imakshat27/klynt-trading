"""Broker abstraction layer (PRD 8.4).

Only the execution service talks to adapters. Strategies and agents never receive an adapter
or credentials: they propose orders, which go through the OMS and risk engine.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from backend.core.domain import OrderStatus, OrderType, Product, Side
from backend.market_data.feed import Quote


class BrokerError(Exception):
    pass


class BrokerTimeout(BrokerError):
    """The request may or may not have reached the broker. Reconcile; never blindly retry."""


class BrokerRejected(BrokerError):
    pass


class BrokerSessionExpired(BrokerError):
    pass


class BrokerRateLimited(BrokerError):
    pass


@dataclass(frozen=True)
class Capabilities:
    order_types: frozenset[OrderType]
    supports_modify: bool = True
    supports_market_data: bool = True
    supports_client_order_id: bool = True
    fractional_quantity: bool = False
    paper: bool = False


@dataclass(frozen=True)
class OrderRequest:
    client_order_id: str
    symbol: str
    exchange: str
    side: Side
    order_type: OrderType
    quantity: Decimal
    limit_price: Decimal | None = None
    trigger_price: Decimal | None = None
    product: Product = Product.DELIVERY  # live brokers only


@dataclass(frozen=True)
class BrokerFill:
    broker_execution_id: str
    quantity: Decimal
    price: Decimal
    executed_at: datetime


@dataclass(frozen=True)
class BrokerOrder:
    broker_order_id: str
    client_order_id: str | None
    symbol: str
    exchange: str
    side: Side
    order_type: OrderType
    quantity: Decimal
    limit_price: Decimal | None
    trigger_price: Decimal | None
    status: OrderStatus
    filled_quantity: Decimal
    average_price: Decimal | None
    rejection_reason: str | None = None
    fills: tuple[BrokerFill, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class BrokerPosition:
    symbol: str
    exchange: str
    quantity: Decimal  # signed; negative = short
    average_price: Decimal
    realized_pnl: Decimal
    # What a broker knows about today, for "Today's P&L" (None = it doesn't say).
    start_quantity: Decimal | None = None  # held at the start of the trading day
    day_quantity: Decimal = Decimal(0)  # net bought (+) or sold (-) today
    day_value: Decimal = Decimal(0)  # sum of quantity x price of today's net trades
    day_realized: Decimal = Decimal(0)  # profit booked on shares both bought and sold today


@dataclass(frozen=True)
class Funds:
    cash: Decimal
    available: Decimal  # cash minus amounts blocked by open buy orders
    blocked: Decimal
    currency: str = "INR"


@dataclass(frozen=True)
class AccountInfo:
    account_id: str
    name: str
    paper: bool


class BrokerAdapter(ABC):
    # True when get_positions() fills start_quantity and the day_* fields, so "Today" can come
    # from prices. Otherwise it is account value now minus account value at the open.
    reports_day_trades: bool = False

    @abstractmethod
    def connect(self) -> None: ...

    @abstractmethod
    def disconnect(self) -> None: ...

    @abstractmethod
    def is_connected(self) -> bool: ...

    @abstractmethod
    def get_account(self) -> AccountInfo: ...

    @abstractmethod
    def get_funds(self) -> Funds: ...

    @abstractmethod
    def get_positions(self) -> list[BrokerPosition]: ...

    def get_holdings(self) -> list[BrokerPosition]:
        """Delivery holdings. Brokers without a holdings/positions split return positions."""
        return [p for p in self.get_positions() if p.quantity != 0]

    @abstractmethod
    def get_orders(self) -> list[BrokerOrder]: ...

    @abstractmethod
    def get_order_by_client_id(self, client_order_id: str) -> BrokerOrder | None:
        """Used after a timeout to learn whether a submission actually reached the broker."""

    @abstractmethod
    def get_quote(self, symbol: str) -> Quote | None: ...

    @abstractmethod
    def place_order(self, order: OrderRequest) -> BrokerOrder: ...

    @abstractmethod
    def modify_order(
        self,
        broker_order_id: str,
        *,
        quantity: Decimal | None = None,
        limit_price: Decimal | None = None,
        trigger_price: Decimal | None = None,
    ) -> BrokerOrder: ...

    @abstractmethod
    def cancel_order(self, broker_order_id: str) -> BrokerOrder: ...

    @abstractmethod
    def get_capabilities(self) -> Capabilities: ...

    def subscribe_market_data(self, symbols: list[str]) -> None:  # noqa: B027 - optional
        return None
