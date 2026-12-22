"""The FYERS broker adapter: Klynt's view of a real FYERS account.

It implements the same BrokerAdapter interface as the paper broker, so the portfolio, risk
engine and execution service treat both alike. Funds, holdings and positions come from the
account cache in `service.py` (FYERS' funds call can be slow); prices come from FyersMarket.

Orders go to FYERS' /orders/sync endpoint. Each request is sent exactly once: on a timeout the
order's outcome is unknown, and the execution service looks it up by its tag instead of resending.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import select

from backend.brokers.base.adapter import (
    AccountInfo,
    BrokerAdapter,
    BrokerError,
    BrokerFill,
    BrokerOrder,
    BrokerPosition,
    BrokerRejected,
    BrokerSessionExpired,
    BrokerTimeout,
    Capabilities,
    Funds,
    OrderRequest,
)
from backend.brokers.fyers import service as fyers_service
from backend.brokers.fyers.client import (
    FyersClient,
    FyersError,
    FyersSessionExpired,
    FyersUnknownOutcome,
)
from backend.brokers.fyers.instruments import fyers_symbol, klynt_symbol
from backend.brokers.fyers.market import FyersMarket
from backend.core.database import session_scope, utcnow
from backend.core.domain import ZERO, OrderStatus, OrderType, Side
from backend.core.models import BrokerConnection, Order
from backend.market_data.feed import IST, Quote
from backend.risk.engine import is_market_open

FYERS_TYPE = {OrderType.LIMIT: 1, OrderType.MARKET: 2, OrderType.STOP: 3, OrderType.STOP_LIMIT: 4}

STATUS = {1: OrderStatus.CANCELLED, 2: OrderStatus.FILLED, 4: OrderStatus.SUBMITTING, 5: OrderStatus.REJECTED,
          6: OrderStatus.OPEN, 7: OrderStatus.CANCELLED}  # 7 = expired at end of day
TYPES = {1: OrderType.LIMIT, 2: OrderType.MARKET, 3: OrderType.STOP, 4: OrderType.STOP_LIMIT}


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def order_tag(client_order_id: str) -> str:
    """FYERS' orderTag allows 1-30 letters and digits, so Klynt's client order id is stored as a
    fingerprint of it. Deterministic, so an order can always be found again after a timeout."""
    return "K" + hashlib.sha256(client_order_id.encode()).hexdigest()[:24]


def _bare_tag(tag: str) -> str:
    return tag.partition(":")[2] if ":" in tag else tag  # the order book may show "1:<tag>"


def _when(text: str | None) -> datetime:
    try:
        return datetime.strptime(text or "", "%d-%b-%Y %H:%M:%S").replace(tzinfo=IST).astimezone(UTC)
    except ValueError:
        return utcnow()


MARKET_CLOSED = ("The market is closed. FYERS only takes orders through its API during market hours, "
                 "9:15 to 3:30 on trading days, so place this order then.")


def order_body(order: OrderRequest) -> dict:
    return {
        "symbol": fyers_symbol(order.symbol),
        "qty": int(order.quantity),
        "type": FYERS_TYPE[order.order_type],
        "side": 1 if order.side == Side.BUY else -1,
        "productType": order.product.value,
        "limitPrice": float(order.limit_price or 0),
        "stopPrice": float(order.trigger_price or 0),
        "validity": "DAY",
        "disclosedQty": 0,
        "offlineOrder": False,  # FYERS' API refuses after-market orders ("AMO ... not supported via API")
        "stopLoss": 0,
        "takeProfit": 0,
        "orderTag": order_tag(order.client_order_id),
    }


def to_broker_order(row: dict, tags: dict[str, str] | None = None, trades: list[dict] = ()) -> BrokerOrder:
    filled = _d(row.get("filledQty"))
    status = STATUS.get(row.get("status"), OrderStatus.UNKNOWN)
    if status == OrderStatus.OPEN and filled > 0:
        status = OrderStatus.PARTIALLY_FILLED
    limit, stop = _d(row.get("limitPrice")), _d(row.get("stopPrice"))
    fills = tuple(
        BrokerFill(broker_execution_id=f"fyers-{t.get('tradeNumber')}", quantity=_d(t.get("tradedQty")),
                   price=_d(t.get("tradePrice")), executed_at=_when(t.get("orderDateTime")))
        for t in trades if str(t.get("orderNumber")) == str(row.get("id"))
    )
    return BrokerOrder(
        broker_order_id=str(row.get("id")),
        # Orders Klynt placed carry its tag; anything else was placed elsewhere (FYERS app or web).
        client_order_id=(tags or {}).get(_bare_tag(str(row.get("orderTag") or ""))),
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
        fills=fills,
    )


def merge_positions(holdings: list[dict], positions: list[dict]) -> list[BrokerPosition]:
    """One row per stock: what you held at the start of the day plus today's net change.

    FYERS reports delivery holdings (`start_quantity` = quantity at the start of the day) and
    today's positions (`quantity` = net bought minus sold today, any product) separately. Both
    are kept on the row, so the portfolio can tell price moves from money spent on buys.
    """
    rows: dict[str, dict] = {}

    def row(item: dict) -> dict:
        return rows.setdefault(item["symbol"], {"exchange": item["exchange"], "qty": ZERO, "cost": ZERO,
                                                "realized": ZERO, "start": ZERO, "day_qty": ZERO,
                                                "day_value": ZERO, "day_realized": ZERO})

    for h in holdings:
        r = row(h)
        qty = h.get("start_quantity", h["quantity"])
        r["qty"] += qty
        r["start"] += qty
        r["cost"] += qty * h["average_price"]
    for p in positions:
        r = row(p)
        r["realized"] += p["realized_pnl"]
        net = p["quantity"]
        r["day_qty"] += net
        r["day_value"] += net * p["average_price"]
        if net >= 0:  # selling holdings books profit against their old cost, not today's
            r["day_realized"] += p["realized_pnl"]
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
                                  average_price=avg.quantize(Decimal("0.0001")), realized_pnl=r["realized"],
                                  start_quantity=r["start"], day_quantity=r["day_qty"],
                                  day_value=r["day_value"], day_realized=r["day_realized"]))
    return out


class FyersBroker(BrokerAdapter):
    reports_day_trades = True  # FYERS' balances lag behind buys, so "Today" comes from prices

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

    def _client(self) -> FyersClient:
        state, creds = self._conn_state()
        if state != fyers_service.CONNECTED:
            raise BrokerSessionExpired("Log in to FYERS from the Brokers page first")
        return FyersClient(creds["app_id"], creds["access_token"], self.http)

    def _tags(self) -> dict[str, str]:
        with session_scope(self.session_factory) as s:
            ids = s.scalars(select(Order.client_order_id).where(Order.connection_id == self.connection_id))
            return {order_tag(cid): cid for cid in ids}

    def get_orders(self) -> list[BrokerOrder]:
        client = self._client()
        try:
            rows, trades = client.orders(), client.trades()
        except FyersSessionExpired as exc:
            raise BrokerSessionExpired("Your FYERS login has expired. Log in again.") from exc
        except FyersError as exc:
            raise BrokerError(str(exc)) from exc
        tags = self._tags()
        return [to_broker_order(r, tags, trades) for r in rows]

    def get_order_by_client_id(self, client_order_id: str) -> BrokerOrder | None:
        return next((o for o in self.get_orders() if o.client_order_id == client_order_id), None)

    def get_quote(self, symbol: str) -> Quote | None:
        return self.market.get_quote(symbol)

    def order_quote(self, symbol: str) -> Quote | None:
        """A price no more than a few seconds old, for the risk check before an order."""
        return self.market.fresh_quote(symbol)

    # --- orders: each request is sent once, never retried -------------------------------------

    def _call(self, fn):
        try:
            return fn()
        except FyersUnknownOutcome as exc:
            raise BrokerTimeout(str(exc)) from exc
        except FyersSessionExpired as exc:
            raise BrokerSessionExpired("Your FYERS login has expired. Log in again to trade.") from exc
        except FyersError as exc:
            # FYERS refused it, or Klynt's own rate limiter stopped it before sending: not placed.
            raise BrokerRejected(str(exc)) from exc

    def _fetch(self, client: FyersClient, broker_order_id: str, fallback: BrokerOrder) -> BrokerOrder:
        """FYERS' reply carries only the order id; read the order back for its status."""
        try:
            row = client.order(broker_order_id)
        except FyersError:
            row = None
        if row is None:
            return fallback
        return to_broker_order(row, self._tags())

    def place_order(self, order: OrderRequest) -> BrokerOrder:
        client = self._client()
        if not is_market_open(utcnow()):
            raise BrokerRejected(MARKET_CLOSED)  # refused here: sending it would only be rejected by FYERS
        body = order_body(order)
        broker_order_id = self._call(lambda: client.place_order(body))
        pending = BrokerOrder(
            broker_order_id=broker_order_id, client_order_id=order.client_order_id, symbol=order.symbol,
            exchange=order.exchange, side=order.side, order_type=order.order_type, quantity=order.quantity,
            limit_price=order.limit_price, trigger_price=order.trigger_price, status=OrderStatus.SUBMITTING,
            filled_quantity=ZERO, average_price=None)
        return self._fetch(client, broker_order_id, pending)

    def _current(self, client: FyersClient, broker_order_id: str) -> BrokerOrder:
        row = self._call(lambda: client.order(broker_order_id))
        if row is None:
            raise BrokerRejected("FYERS has no order with that id today")
        return to_broker_order(row, self._tags())

    def modify_order(self, broker_order_id: str, *, quantity: Decimal | None = None,
                     limit_price: Decimal | None = None, trigger_price: Decimal | None = None) -> BrokerOrder:
        client = self._client()
        now = self._current(client, broker_order_id)
        body = {"id": broker_order_id, "type": FYERS_TYPE[now.order_type],
                "qty": int(quantity if quantity is not None else now.quantity),
                "limitPrice": float(limit_price if limit_price is not None else now.limit_price or 0),
                "stopPrice": float(trigger_price if trigger_price is not None else now.trigger_price or 0)}
        self._call(lambda: client.modify_order(body))
        return self._fetch(client, broker_order_id, now)

    def cancel_order(self, broker_order_id: str) -> BrokerOrder:
        client = self._client()
        self._call(lambda: client.cancel_order(broker_order_id))
        return self._current(client, broker_order_id)

    def get_capabilities(self) -> Capabilities:
        return Capabilities(order_types=frozenset(OrderType), supports_client_order_id=True, paper=False)

