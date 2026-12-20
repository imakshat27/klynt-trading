"""Portfolio valuation from broker-reported positions and funds (PRD 8.5)."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from backend.brokers.base.adapter import BrokerAdapter
from backend.core.database import utcnow
from backend.core.domain import ZERO
from backend.core.models import BrokerConnection, DailyEquity
from backend.risk.engine import IST


@dataclass(frozen=True)
class PositionView:
    symbol: str
    exchange: str
    quantity: Decimal
    average_price: Decimal
    last_price: Decimal | None
    market_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal


@dataclass(frozen=True)
class PortfolioView:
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
    positions: list[PositionView]
    as_of: datetime


def trading_date(now: datetime) -> str:
    return now.astimezone(IST).date().isoformat()


def valuate(session: Session, connection: BrokerConnection, broker: BrokerAdapter) -> PortfolioView:
    now = utcnow()
    funds = broker.get_funds()
    views: list[PositionView] = []
    for p in broker.get_positions():
        quote = broker.get_quote(p.symbol)
        last = quote.last if quote else None
        mark = last if last is not None else p.average_price
        views.append(
            PositionView(
                symbol=p.symbol,
                exchange=p.exchange,
                quantity=p.quantity,
                average_price=p.average_price,
                last_price=last,
                market_value=p.quantity * mark,
                unrealized_pnl=(mark - p.average_price) * p.quantity,
                realized_pnl=p.realized_pnl,
            )
        )
    positions_value = sum((v.market_value for v in views), ZERO)
    equity = funds.cash + positions_value
    opening = _opening_equity(session, connection.id, trading_date(now), equity)
    return PortfolioView(
        connection_id=connection.id,
        mode=connection.mode,
        cash=funds.cash,
        available_funds=funds.available,
        blocked_funds=funds.blocked,
        positions_value=positions_value,
        equity=equity,
        unrealized_pnl=sum((v.unrealized_pnl for v in views), ZERO),
        realized_pnl=sum((v.realized_pnl for v in views), ZERO),
        opening_equity=opening,
        day_pnl=equity - opening,
        positions=views,
        as_of=now,
    )


def _opening_equity(session: Session, connection_id: str, day: str, current: Decimal) -> Decimal:
    """The first valuation seen on a trading day becomes that day's baseline."""
    row = session.get(DailyEquity, (connection_id, day))
    if row is not None:
        return row.opening_equity
    session.add(DailyEquity(connection_id=connection_id, trading_date=day, opening_equity=current))
    session.flush()
    return current
