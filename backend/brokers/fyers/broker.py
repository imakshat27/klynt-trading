"""The FYERS broker adapter: Klynt's view of a real FYERS account.

It implements the same BrokerAdapter interface as the paper broker, so the portfolio, risk
engine and execution service treat both alike. Funds, holdings and positions come from the
account cache in `service.py` (FYERS' funds call can be slow); prices come from FyersMarket.

Placing, changing and cancelling orders is not switched on yet: those calls are refused, so a
workspace in live mode is view-only until live orders are built and reviewed separately.
"""

from __future__ import annotations

from decimal import Decimal

from backend.brokers.base.adapter import (
    AccountInfo,
    BrokerAdapter,
    BrokerError,
    BrokerOrder,
    BrokerPosition,
    BrokerRejected,
    BrokerSessionExpired,
    Capabilities,
    Funds,
    OrderRequest,
)
from backend.brokers.fyers import service as fyers_service
from backend.brokers.fyers.client import FyersClient, FyersError, FyersSessionExpired
from backend.brokers.fyers.instruments import klynt_symbol
from backend.brokers.fyers.market import FyersMarket
from backend.core.database import session_scope
from backend.core.domain import ZERO, OrderStatus, OrderType, Side
from backend.core.models import BrokerConnection
from backend.market_data.feed import Quote

LIVE_ORDERS_OFF = "Live orders aren't switched on in Klynt yet. Switch to paper to trade."

STATUS = {1: OrderStatus.CANCELLED, 2: OrderStatus.FILLED, 4: OrderStatus.SUBMITTING, 5: OrderStatus.REJECTED,
          6: OrderStatus.OPEN, 7: OrderStatus.CANCELLED}  # 7 = expired at end of day
TYPES = {1: OrderType.LIMIT, 2: OrderType.MARKET, 3: OrderType.STOP, 4: OrderType.STOP_LIMIT}


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def to_broker_order(row: dict) -> BrokerOrder:
    filled = _d(row.get("filledQty"))
    status = STATUS.get(row.get("status"), OrderStatus.UNKNOWN)
    if status == OrderStatus.OPEN and filled > 0:
        status = OrderStatus.PARTIALLY_FILLED
    tag = str(row.get("orderTag") or "")
    limit, stop = _d(row.get("limitPrice")), _d(row.get("stopPrice"))
    return BrokerOrder(
        broker_order_id=str(row.get("id")),
        client_order_id=tag[2:] if tag.startswith("1:") else None,  # "1:" marks tags we set
        symbol=klynt_symbol(str(row.get("symbol", ""))),
        exchange=str(row.get("symbol", "NSE:")).partition(":")[0] or "NSE",
        side=Side.BUY if row.get("side") == 1 else Side.SELL,
        order_type=TYPES.get(row.get("type"), OrderType.LIMIT),
        quantity=_d(row.get("qty")),
        limit_price=limit or None,
        trigger_price=stop or None,
        status=status,
        filled_quantity=filled,
        average_price=_d(row.get("tradedPrice")) or None,
        rejection_reason=(row.get("message") or None) if status == OrderStatus.REJECTED else None,
    )


def merge_positions(holdings: list[dict], positions: list[dict]) -> list[BrokerPosition]:
    """One row per stock: what you held at the start of the day plus today's net change.

    FYERS reports delivery holdings (`start_quantity` = quantity at the start of the day) and
    today's positions (`quantity` = net bought minus sold today, any product) separately.
    """
    rows: dict[str, dict] = {}
    for h in holdings:
        r = rows.setdefault(h["symbol"], {"exchange": h["exchange"], "qty": ZERO, "cost": ZERO, "realized": ZERO})
        qty = h.get("start_quantity", h["quantity"])
        r["qty"] += qty
        r["cost"] += qty * h["average_price"]
    for p in positions:
        r = rows.setdefault(p["symbol"], {"exchange": p["exchange"], "qty": ZERO, "cost": ZERO, "realized": ZERO})
        r["realized"] += p["realized_pnl"]
        net = p["quantity"]
        if net > 0 and r["qty"] >= 0:  # adding to a long: blend the prices
            r["cost"] += net * p["average_price"]
        elif r["qty"] == 0:
            r["cost"] = net * p["average_price"]
        elif r["qty"] != 0:  # reducing: the remaining shares keep their cost
            r["cost"] = r["cost"] / r["qty"] * (r["qty"] + net)
        r["qty"] += net
    out = []
    for symbol, r in rows.items():
        avg = (r["cost"] / r["qty"]) if r["qty"] else ZERO
        out.append(BrokerPosition(symbol=symbol, exchange=r["exchange"], quantity=r["qty"],
                                  average_price=avg.quantize(Decimal("0.0001")), realized_pnl=r["realized"]))
    return out


class FyersBroker(BrokerAdapter):
    def __init__(self, session_factory, http, connection_id: str, market: FyersMarket) -> None:
        self.session_factory, self.http, self.connection_id, self.market = session_factory, http, connection_id, market

    # --- connection ------------------------------------------------------------------

    def _conn_state(self) -> tuple[str, dict]:
        with session_scope(self.session_factory) as s:
            conn = s.get(BrokerConnection, self.connection_id)
            if conn is None:
                return fyers_service.NOT_CONFIGURED, {}
            return fyers_service.status(conn)["status"], {**fyers_service.read(conn), "workspace_id": conn.workspace_id}

    def connect(self) -> None:
        pass  # nothing to open: every call carries the stored token. The runtime starts price polling.

    def disconnect(self) -> None:
        pass

    def is_connected(self) -> bool:
        return self._conn_state()[0] == fyers_service.CONNECTED

    def _account(self) -> dict:
        state, creds = self._conn_state()
        if state != fyers_service.CONNECTED:
            raise BrokerSessionExpired("Log in to FYERS from the Brokers page to see your live account")
        with session_scope(self.session_factory) as s:
            try:
                return fyers_service.account(s, creds["workspace_id"], self.http)
            except FyersSessionExpired as exc:
                raise BrokerSessionExpired("Your FYERS login has expired. Log in again.") from exc
            except (FyersError, fyers_service.FyersNotConnected) as exc:
                raise BrokerError(str(exc)) from exc

    def get_account(self) -> AccountInfo:
        _, creds = self._conn_state()
        return AccountInfo(account_id=creds.get("app_id", ""), name=creds.get("connected_as") or "FYERS", paper=False)

    def get_funds(self) -> Funds:
        funds = self._account()["funds"]
        if funds is None:
            raise BrokerError("FYERS hasn't sent your funds yet. Klynt keeps asking; try again in a few seconds.")
        return Funds(cash=funds["total"], available=funds["available"],
                     blocked=funds["utilized"])

    def get_positions(self) -> list[BrokerPosition]:
        acct = self._account()
        merged = merge_positions(acct["holdings"], acct["positions"])
        self.market.watch(p.symbol for p in merged)  # keep their prices fresh
        return merged

    def get_orders(self) -> list[BrokerOrder]:
        state, creds = self._conn_state()
        if state != fyers_service.CONNECTED:
            raise BrokerSessionExpired("Log in to FYERS first")
        try:
            rows = FyersClient(creds["app_id"], creds["access_token"], self.http).orders()
        except FyersError as exc:
            raise BrokerError(str(exc)) from exc
        return [to_broker_order(r) for r in rows]

    def get_order_by_client_id(self, client_order_id: str) -> BrokerOrder | None:
        return next((o for o in self.get_orders() if o.client_order_id == client_order_id), None)

    def get_quote(self, symbol: str) -> Quote | None:
        return self.market.get_quote(symbol)

    # --- orders: not switched on yet ------------------------------------------------------

    def place_order(self, order: OrderRequest) -> BrokerOrder:
        raise BrokerRejected(LIVE_ORDERS_OFF)

    def modify_order(self, broker_order_id: str, *, quantity: Decimal | None = None,
                     limit_price: Decimal | None = None, trigger_price: Decimal | None = None) -> BrokerOrder:
        raise BrokerRejected(LIVE_ORDERS_OFF)

    def cancel_order(self, broker_order_id: str) -> BrokerOrder:
        raise BrokerRejected(LIVE_ORDERS_OFF)

    def get_capabilities(self) -> Capabilities:
        return Capabilities(order_types=frozenset(OrderType), supports_client_order_id=True, paper=False)

