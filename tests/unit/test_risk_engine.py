from datetime import UTC, datetime, timedelta
from decimal import Decimal as D

from backend.core.domain import OrderOrigin, OrderType, Side
from backend.market_data.feed import Quote
from backend.risk.engine import (
    PolicySnapshot,
    ProposedOrder,
    RiskContext,
    evaluate,
    is_market_open,
)

NOW = datetime(2026, 12, 15, 6, 0, tzinfo=UTC)  # 11:30 IST, a Tuesday
POLICY = PolicySnapshot(
    max_order_quantity=D(100), max_order_value=D(50000), max_position_value=D(100000),
    max_daily_loss=D(5000), max_orders_per_day=50, max_orders_per_minute=5,
    max_price_deviation_pct=D(5), max_quote_age_seconds=10,
)


def ctx(**kw) -> RiskContext:
    base = dict(now=NOW, quote=Quote("INFY", D(1000), D("999.95"), D("1000.05"), NOW), position_quantity=D(0),
                available_funds=D(1_000_000), orders_today=0, orders_last_minute=0, daily_pnl=D(0))
    return RiskContext(**{**base, **kw})


def order(**kw) -> ProposedOrder:
    base = dict(symbol="INFY", side=Side.BUY, order_type=OrderType.MARKET, quantity=D(10), origin=OrderOrigin.MANUAL)
    return ProposedOrder(**{**base, **kw})


def rules(decision) -> set[str]:
    return {v.rule for v in decision.violations}


def test_clean_order_passes():
    assert evaluate(order(), POLICY, ctx()).passed


def test_emergency_stop_blocks_automated_but_not_manual():
    stopped = PolicySnapshot(**{**POLICY.__dict__, "emergency_stop": True})
    assert "emergency_stop" in rules(evaluate(order(origin=OrderOrigin.STRATEGY), stopped, ctx()))
    assert "emergency_stop" in rules(evaluate(order(origin=OrderOrigin.AGENT), stopped, ctx()))
    assert evaluate(order(), stopped, ctx()).passed


def test_stale_market_data_blocks():
    stale = Quote("INFY", D(1000), D(999), D(1001), NOW - timedelta(seconds=60))
    assert "stale_market_data" in rules(evaluate(order(), POLICY, ctx(quote=stale)))


def test_missing_quote_fails_closed():
    assert "market_data" in rules(evaluate(order(), POLICY, ctx(quote=None)))


def test_fat_finger_limit_price():
    d = evaluate(order(order_type=OrderType.LIMIT, limit_price=D(1200)), POLICY, ctx())
    assert "price_deviation" in rules(d)


def test_tick_size_and_missing_limit():
    assert "price" in rules(evaluate(order(order_type=OrderType.LIMIT, limit_price=D("1000.03")), POLICY, ctx()))
    assert "price" in rules(evaluate(order(order_type=OrderType.LIMIT), POLICY, ctx()))


def test_quantity_and_value_limits():
    assert "max_order_quantity" in rules(evaluate(order(quantity=D(101)), POLICY, ctx()))
    assert "max_order_value" in rules(evaluate(order(quantity=D(60)), POLICY, ctx()))


def test_insufficient_funds():
    assert "insufficient_funds" in rules(evaluate(order(), POLICY, ctx(available_funds=D(500))))


def test_daily_loss_blocks_new_risk_but_allows_reducing():
    hurt = ctx(daily_pnl=D(-6000), position_quantity=D(20))
    assert "max_daily_loss" in rules(evaluate(order(), POLICY, hurt))
    assert evaluate(order(side=Side.SELL, quantity=D(20)), POLICY, hurt).passed


def test_position_exposure_ignores_reducing_orders():
    big = ctx(position_quantity=D(120))  # 120 * 1000 = 120k > 100k limit
    assert "max_position_exposure" in rules(evaluate(order(), POLICY, big))
    assert evaluate(order(side=Side.SELL), POLICY, big).passed


def test_rate_limits_and_duplicates():
    assert "max_order_frequency" in rules(evaluate(order(), POLICY, ctx(orders_last_minute=5)))
    assert "max_orders_per_day" in rules(evaluate(order(), POLICY, ctx(orders_today=50)))
    assert "duplicate_order" in rules(evaluate(order(), POLICY, ctx(duplicate_of="ord_1")))


def test_allow_and_block_lists():
    allow = PolicySnapshot(**{**POLICY.__dict__, "allowed_symbols": ("TCS",)})
    block = PolicySnapshot(**{**POLICY.__dict__, "blocked_symbols": ("INFY",)})
    assert "instrument_allowlist" in rules(evaluate(order(), allow, ctx()))
    assert "instrument_blocklist" in rules(evaluate(order(), block, ctx()))


def test_strategy_capital_allocation():
    d = evaluate(order(origin=OrderOrigin.STRATEGY), POLICY, ctx(allocation_remaining=D(5000)))
    assert "capital_allocation" in rules(d)


def test_market_hours():
    assert is_market_open(NOW)
    assert not is_market_open(NOW.replace(hour=12))  # 17:30 IST
    assert not is_market_open(datetime(2026, 12, 19, 6, 0, tzinfo=UTC))  # Saturday


def test_reports_all_violations_not_just_first():
    d = evaluate(order(quantity=D(500)), POLICY, ctx(available_funds=D(1), orders_last_minute=9))
    assert {"max_order_quantity", "max_order_value", "insufficient_funds", "max_order_frequency"} <= rules(d)
