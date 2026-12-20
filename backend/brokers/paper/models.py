"""State of the internal paper broker.

These tables play the role of an external broker's books. Klynt's OMS (`orders`,
`executions`) is reconciled against them exactly as it would be against a real broker.
"""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from backend.core.database import Base, Money, UTCDateTime, utcnow
from backend.core.domain import new_id


class PaperAccount(Base):
    __tablename__ = "paper_accounts"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)  # = broker connection id
    cash: Mapped[Decimal] = mapped_column(Money)
    starting_cash: Mapped[Decimal] = mapped_column(Money)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class PaperPosition(Base):
    __tablename__ = "paper_positions"

    account_id: Mapped[str] = mapped_column(ForeignKey("paper_accounts.id"), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(40), primary_key=True)
    exchange: Mapped[str] = mapped_column(String(20))
    quantity: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    average_price: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    realized_pnl: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))


class PaperOrder(Base):
    __tablename__ = "paper_orders"
    __table_args__ = (UniqueConstraint("account_id", "client_order_id"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("pord"))
    account_id: Mapped[str] = mapped_column(ForeignKey("paper_accounts.id"), index=True)
    client_order_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    symbol: Mapped[str] = mapped_column(String(40))
    exchange: Mapped[str] = mapped_column(String(20))
    side: Mapped[str] = mapped_column(String(4))
    order_type: Mapped[str] = mapped_column(String(12))
    quantity: Mapped[Decimal] = mapped_column(Money)
    limit_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    trigger_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    triggered: Mapped[bool] = mapped_column(default=False)
    status: Mapped[str] = mapped_column(String(20), index=True)
    filled_quantity: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    average_price: Mapped[Decimal | None] = mapped_column(Money, nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class PaperFill(Base):
    __tablename__ = "paper_fills"

    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("pfill"))
    order_id: Mapped[str] = mapped_column(ForeignKey("paper_orders.id"), index=True)
    quantity: Mapped[Decimal] = mapped_column(Money)
    price: Mapped[Decimal] = mapped_column(Money)
    executed_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
