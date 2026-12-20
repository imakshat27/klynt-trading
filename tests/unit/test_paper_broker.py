from decimal import Decimal as D

import pytest

from backend.brokers.base.adapter import BrokerRejected, BrokerTimeout, OrderRequest
from backend.core.domain import OrderStatus, OrderType, Side


def req(cid, symbol="INFY", side=Side.BUY, otype=OrderType.MARKET, qty=D(10), limit=None, trigger=None):
    return OrderRequest(cid, symbol, "NSE", side, otype, qty, limit, trigger)


def test_market_buy_fills_with_slippage_and_updates_cash(broker, feed):
    feed.set_price("INFY", D(1000))
    before = broker.get_funds().cash
    o = broker.place_order(req("c1"))
    assert o.status == OrderStatus.FILLED
    assert o.average_price > D("1000.05")  # paid the ask plus slippage
    assert broker.get_funds().cash == before - o.average_price * 10
    (pos,) = broker.get_positions()
    assert pos.quantity == 10 and pos.average_price == o.average_price


def test_place_order_is_idempotent_on_client_id(broker):
    a = broker.place_order(req("same"))
    b = broker.place_order(req("same"))
    assert a.broker_order_id == b.broker_order_id
    assert len(broker.get_orders()) == 1


def test_limit_order_rests_until_marketable(broker, feed):
    feed.set_price("ITC", D(420))
    o = broker.place_order(req("l1", "ITC", otype=OrderType.LIMIT, limit=D(410)))
    assert o.status == OrderStatus.OPEN
    feed.set_price("ITC", D(409))
    assert broker.match_open_orders() == 1
    filled = broker.get_order_by_client_id("l1")
    assert filled.status == OrderStatus.FILLED and filled.average_price <= D(410)


def test_stop_order_triggers_on_last_price(broker, feed):
    feed.set_price("SBIN", D(800))
    broker.place_order(req("b", "SBIN", qty=D(5)))
    stop = broker.place_order(req("s", "SBIN", side=Side.SELL, otype=OrderType.STOP, qty=D(5), trigger=D(780)))
    assert stop.status == OrderStatus.OPEN
    feed.set_price("SBIN", D(790))
    broker.match_open_orders()
    assert broker.get_order_by_client_id("s").status == OrderStatus.OPEN
    feed.set_price("SBIN", D(779))
    broker.match_open_orders()
    assert broker.get_order_by_client_id("s").status == OrderStatus.FILLED


def test_partial_fills(broker, feed):
    broker.max_fill_quantity = D(4)
    o = broker.place_order(req("p", qty=D(10)))
    assert o.status == OrderStatus.PARTIALLY_FILLED and o.filled_quantity == 4
    broker.match_open_orders()
    broker.match_open_orders()
    final = broker.get_order_by_client_id("p")
    assert final.status == OrderStatus.FILLED and len(final.fills) == 3


def test_realized_pnl_on_close(broker, feed):
    broker.slippage_bps = D(0)
    feed.set_price("TCS", D(3500))
    broker.place_order(req("b", "TCS", qty=D(2)))
    buy_px = broker.get_positions()[0].average_price
    feed.set_price("TCS", D(3600))
    sell = broker.place_order(req("s", "TCS", side=Side.SELL, qty=D(2)))
    (pos,) = broker.get_positions()
    assert pos.quantity == 0
    assert pos.realized_pnl == (sell.average_price - buy_px) * 2


def test_rejects_short_selling_and_insufficient_funds(broker):
    assert broker.place_order(req("s", side=Side.SELL)).status == OrderStatus.REJECTED
    assert broker.place_order(req("big", qty=D(100000))).rejection_reason == "Insufficient funds"


def test_cancel_and_modify(broker, feed):
    feed.set_price("ITC", D(420))
    o = broker.place_order(req("m", "ITC", otype=OrderType.LIMIT, limit=D(400)))
    modified = broker.modify_order(o.broker_order_id, quantity=D(20))
    assert modified.quantity == 20
    assert broker.cancel_order(o.broker_order_id).status == OrderStatus.CANCELLED
    with pytest.raises(BrokerRejected):
        broker.cancel_order(o.broker_order_id)


def test_fault_injection_timeout_after_accept_still_records_order(broker):
    broker.inject_faults.add("timeout_after_accept")
    with pytest.raises(BrokerTimeout):
        broker.place_order(req("t"))
    assert broker.get_order_by_client_id("t").status == OrderStatus.FILLED
