"""The arithmetic behind live mode: pacing the daily allowance, the symbol master, positions."""

from datetime import datetime
from decimal import Decimal

import pytest

from backend.brokers.fyers.broker import merge_positions, order_tag, to_broker_order
from backend.brokers.fyers.instruments import klynt_symbol, parse_master
from backend.brokers.fyers.market import (
    CHART_RESERVE,
    HARD_CAP,
    MIN_POLL_SECONDS,
    OFF_HOURS_POLL_SECONDS,
    DataBudget,
    poll_interval,
    to_quote,
)
from backend.core.domain import OrderStatus, Side
from backend.core.models import BrokerConnection, Workspace
from backend.market_data.feed import IST
from backend.portfolio.service import position_day_pnl


def ist(hour: int, minute: int = 0, day: int = 21) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=IST)  # 21 Dec 2026 is a Monday


def test_a_full_allowance_lasts_the_whole_session():
    # At 09:15 with nothing used: ~3,600 requests over 6h15m is about one poll every 6 seconds.
    seconds = poll_interval(ist(9, 15), HARD_CAP, requests_per_poll=1)
    assert 6 <= seconds <= 7
    polls = (ist(15, 30) - ist(9, 15)).total_seconds() / seconds
    assert polls <= HARD_CAP - CHART_RESERVE


def test_more_symbols_poll_less_often():
    one = poll_interval(ist(10), HARD_CAP, requests_per_poll=1)
    three = poll_interval(ist(10), HARD_CAP, requests_per_poll=3)  # 101-150 symbols
    assert three == pytest.approx(one * 3)


def test_never_faster_than_the_floor():
    assert poll_interval(ist(15, 29), HARD_CAP, requests_per_poll=1) == MIN_POLL_SECONDS


def test_outside_market_hours_polls_rarely():
    assert poll_interval(ist(20), HARD_CAP, 1) == OFF_HOURS_POLL_SECONDS
    assert poll_interval(ist(8), HARD_CAP, 1) == OFF_HOURS_POLL_SECONDS
    assert poll_interval(ist(11, day=26), HARD_CAP, 1) == OFF_HOURS_POLL_SECONDS  # Saturday


def test_polling_stops_before_the_chart_reserve():
    assert poll_interval(ist(11), CHART_RESERVE, 1) is None
    assert poll_interval(ist(11), CHART_RESERVE + 1, 1) is not None


def test_budget_survives_a_restart_and_resets_daily(session_factory):
    with session_factory() as s:
        ws = Workspace(name="T")
        s.add(ws)
        s.flush()
        conn = BrokerConnection(workspace_id=ws.id, broker="fyers", mode="live", label="FYERS")
        s.add(conn)
        s.commit()
        conn_id = conn.id
    now = [ist(10)]
    budget = DataBudget(session_factory, conn_id, clock=lambda: now[0])
    assert budget.spend(3)
    assert DataBudget(session_factory, conn_id, clock=lambda: now[0]).used() == 3  # e.g. after a redeploy
    assert not budget.spend(HARD_CAP)  # can't overspend
    assert not budget.spend(1, keep=HARD_CAP - 3)  # nor dip into a reserve
    now[0] = ist(10, day=22)
    assert budget.used() == 0  # a new trading day


def test_symbol_master_keeps_nse_stocks_only():
    text = "\n".join([
        "10100000003045,STATE BANK OF INDIA,0,1,0.05,INE062A01020,0915-1530|1815-1915:,2026-12-21,,NSE:SBIN-EQ,10,10,3045,SBIN,",
        "10100000999,TRADE FOR TRADE LTD,0,1,0.01,INE1,0915-1530:,2026-12-21,,NSE:TFT-BE,10,10,999,TFT,",
        "10100000998,SOME BOND,0,1,0.01,INE2,0915-1530:,2026-12-21,,NSE:SGBJAN-GB,10,10,998,SGBJAN,",
        "broken,row",
    ])
    rows = {r.symbol: r for r in parse_master(text)}
    assert set(rows) == {"SBIN", "TFT"}
    assert rows["SBIN"].tick_size == Decimal("0.05") and rows["SBIN"].fyers_symbol == "NSE:SBIN-EQ"


def test_symbol_names_convert_both_ways():
    assert klynt_symbol("NSE:SBIN-EQ") == "SBIN"
    assert klynt_symbol("NSE:BAJAJ-AUTO-EQ") == "BAJAJ-AUTO"  # a hyphen inside the name survives
    assert klynt_symbol("NSE:NIFTY50-INDEX") == "NIFTY50-INDEX"


def test_quote_without_a_price_is_skipped():
    at = ist(10)
    assert to_quote({"n": "NSE:SBIN-EQ", "s": "error", "v": {}}, at) is None
    q = to_quote({"n": "NSE:SBIN-EQ", "s": "ok", "v": {"lp": 592.5}}, at)
    assert q.symbol == "SBIN" and q.bid == q.ask == Decimal("592.5") and q.simulated is False


def _holding(symbol, qty, avg):
    return {"symbol": symbol, "exchange": "NSE", "quantity": Decimal(qty), "start_quantity": Decimal(qty),
            "average_price": Decimal(avg)}


def _position(symbol, qty, avg, realized="0"):
    return {"symbol": symbol, "exchange": "NSE", "quantity": Decimal(qty), "average_price": Decimal(avg),
            "realized_pnl": Decimal(realized)}


def test_buying_more_of_a_holding_blends_the_price():
    [p] = merge_positions([_holding("SBIN", "10", "500")], [_position("SBIN", "10", "600")])
    assert p.quantity == 20 and p.average_price == Decimal("550.0000")


def test_selling_part_of_a_holding_keeps_its_cost():
    [p] = merge_positions([_holding("SBIN", "10", "500")], [_position("SBIN", "-4", "600", realized="400")])
    assert p.quantity == 6 and p.average_price == Decimal("500.0000") and p.realized_pnl == 400


def test_selling_a_whole_holding_leaves_nothing_open():
    [p] = merge_positions([_holding("SBIN", "10", "500")], [_position("SBIN", "-10", "600", realized="1000")])
    assert p.quantity == 0 and p.realized_pnl == 1000


def _today(holdings, positions, last, prev_close):
    [p] = merge_positions(holdings, positions)
    return position_day_pnl(p, Decimal(last), Decimal(prev_close))


def test_buying_today_is_not_a_profit():
    # Bought 3 at 5.74 and the price hasn't moved: spending money made nothing.
    assert _today([], [_position("IDEA", "3", "5.74")], "5.74", "5.50") == 0
    # It ticks up 0.10: 3 shares made 0.30, measured from the price paid, not yesterday's close.
    assert _today([], [_position("IDEA", "3", "5.74")], "5.84", "5.50") == Decimal("0.30")


def test_shares_held_overnight_count_from_yesterdays_close():
    assert _today([_holding("SBIN", "10", "500")], [], "610", "600") == 100


def test_selling_a_holding_today_counts_the_sale_against_yesterdays_close():
    # Sold 4 of 10 at 605 (close 600); the other 6 are at 610: 4 x 5 + 6 x 10.
    got = _today([_holding("SBIN", "10", "500")], [_position("SBIN", "-4", "605", realized="420")], "610", "600")
    assert got == 80


def test_a_round_trip_today_counts_what_it_booked():
    assert _today([], [_position("IDEA", "0", "0", realized="1.20")], "6", "5.5") == Decimal("1.20")


def test_order_book_rows_map_to_klynt_statuses():
    tag = order_tag("web-abc123")
    row = {"id": "23080400000001", "symbol": "NSE:SBIN-EQ", "side": -1, "type": 1, "qty": 5, "filledQty": 2,
           "limitPrice": 600, "stopPrice": 0, "status": 6, "tradedPrice": 600, "orderTag": f"1:{tag}"}
    trades = [{"orderNumber": "23080400000001", "tradeNumber": "T1", "tradedQty": 2, "tradePrice": 600,
               "orderDateTime": "21-Dec-2026 10:15:00"},
              {"orderNumber": "someone-else", "tradeNumber": "T2", "tradedQty": 9, "tradePrice": 1}]
    o = to_broker_order(row, {tag: "web-abc123"}, trades)
    assert (o.symbol, o.side, o.status, o.client_order_id) == ("SBIN", Side.SELL, OrderStatus.PARTIALLY_FILLED,
                                                              "web-abc123")
    assert o.trigger_price is None and o.limit_price == 600
    assert [(f.broker_execution_id, f.quantity) for f in o.fills] == [("fyers-T1", 2)]
    assert o.fills[0].executed_at.hour == 4  # 10:15 IST is 04:45 UTC
    assert to_broker_order(row).client_order_id is None  # not one of Klynt's: placed elsewhere


def test_order_tags_fit_fyers_rules():
    tag = order_tag("cid_" + "f" * 32)
    assert tag.isalnum() and 1 <= len(tag) <= 30
    assert tag == order_tag("cid_" + "f" * 32) and tag != order_tag("cid_other")
