"""The backtester's honesty: no peeking ahead, real costs, splits corrected, sums that add up."""

import random
from datetime import date, timedelta
from decimal import Decimal

import pytest

from backend.backtesting.book import affordable
from backend.backtesting.costs import charges
from backend.backtesting.engine import run
from backend.core.database import session_scope
from backend.core.models import DailyBar, PriceHistoryDay
from backend.market_data.history import Bar
from backend.strategies.base import Signal, Strategy
from backend.strategies.templates import TEMPLATES

D = Decimal
DAY0 = date(2024, 1, 1)


def bar(i: int, open_, close=None, *, high=None, low=None, volume=10_000_000) -> Bar:
    o, c = D(str(open_)), D(str(open_ if close is None else close))
    return Bar("X", DAY0 + timedelta(days=i), o, D(str(high)) if high else max(o, c) + 1,
               D(str(low)) if low else min(o, c) - 1, c, volume)


class Script(Strategy):
    """Says whatever the test tells it to on each day."""

    key = name = summary = idea = weakness = "script"
    params = ()
    plan: dict[int, Signal] = {}

    def setup(self):
        self.i = -1

    def warmup(self):
        return 0

    def on_bar(self, bar, holding):
        self.i += 1
        return self.plan.get(self.i, Signal.HOLD)


def script(**days) -> Script:
    s = Script()
    s.plan = {int(k[1:]): Signal(v) for k, v in days.items()}
    return s


def test_delivery_charges_by_hand():
    # Buy Rs 10,000: brokerage 20 (0.3% would be 30), exchange 0.297, GST 3.65346, STT 10, SEBI 0.01, stamp 1.5
    assert charges(D(10000), buy=True) == D("35.46")
    # Sell: no stamp duty, plus Rs 12.50 + GST to take the shares out of the demat account
    assert charges(D(10000), buy=False) == D("48.71")
    assert charges(D(1000), buy=True) == D("4.73")  # 0.3% = Rs 3 is under the cap


def test_affordable_leaves_room_for_charges():
    qty = affordable(D(1000), D(100))
    assert qty == 9  # ten shares cost exactly 1,000, with nothing left for charges
    assert affordable(D(50), D(100)) == 0


def test_a_signal_fills_at_the_next_days_open():
    bars = [bar(0, 100), bar(1, 110, 115), bar(2, 120), bar(3, 130, 90), bar(4, 95)]
    r = run(bars, script(d0="BUY", d2="SELL"), start=DAY0, capital=D(100000))
    [t] = r.trades
    assert (t.entry_date, t.entry_price) == (bars[1].trading_date, D(110))
    assert (t.exit_date, t.exit_price) == (bars[3].trading_date, D(130))
    assert t.pnl == t.quantity * D(20) - t.costs and r.final == D(100000) + t.pnl


def test_slippage_makes_both_sides_worse():
    bars = [bar(i, 100) for i in range(4)]
    [t] = run(bars, script(d0="BUY", d1="SELL"), start=DAY0, capital=D(10000), slippage=D("0.01")).trades
    assert t.entry_price == D(101) and t.exit_price == D(99)


def test_a_signal_on_the_last_day_never_fills():
    r = run([bar(0, 100), bar(1, 100)], script(d1="BUY"), start=DAY0, capital=D(10000))
    assert r.trades == [] and r.final == D(10000)


def test_a_locked_stock_makes_the_order_wait():
    locked = bar(1, 120, high=120, low=120)  # upper circuit all day: nobody is selling
    bars = [bar(0, 100), locked, bar(2, 125), bar(3, 125)]
    r = run(bars, script(d0="BUY"), start=DAY0, capital=D(10000))
    assert r.trades[0].entry_date == bars[2].trading_date and r.delayed_orders == 1
    cancelled = run(bars, script(d0="BUY", d1="SELL"), start=DAY0, capital=D(10000))
    assert cancelled.trades == []  # the strategy changed its mind while waiting


def test_earlier_days_only_warm_up_the_strategy():
    bars = [bar(i, 100 + i) for i in range(10)]
    r = run(bars, script(d2="BUY", d6="BUY"), start=bars[5].trading_date, capital=D(10000))
    assert [t.entry_date for t in r.trades] == [bars[7].trading_date]
    assert len(r.curve) == 5


def _random_bars(seed: int, n: int = 400) -> list[Bar]:
    rng, price, out = random.Random(seed), 200.0, []
    for i in range(n):
        o = price * (1 + rng.gauss(0, 0.01))
        price = o * (1 + rng.gauss(0.0003, 0.02))
        out.append(bar(i, round(o, 2), round(price, 2)))
    return out


@pytest.mark.parametrize("key", TEMPLATES)
def test_the_future_cannot_change_the_past(key):
    """Rewrite every price after day 250: nothing up to day 250 may differ."""
    bars, other = _random_bars(1), _random_bars(2)
    changed = bars[:251] + other[251:]
    a = run(bars, TEMPLATES[key](), start=bars[60].trading_date, capital=D(100000))
    b = run(changed, TEMPLATES[key](), start=bars[60].trading_date, capital=D(100000))
    cut = 251 - 60
    assert a.curve[:cut] == b.curve[:cut] and a.curve[cut:] != b.curve[cut:]


@pytest.mark.parametrize("key", TEMPLATES)
def test_the_books_balance(key):
    r = run(_random_bars(3), TEMPLATES[key](), start=DAY0, capital=D(100000), slippage=D("0.001"))
    assert r.trades  # otherwise this proves nothing
    assert abs(r.capital + sum(t.pnl for t in r.trades) - r.final) < D("0.05") * len(r.trades)
    assert sum(t.costs for t in r.trades) == r.total_costs


def test_statistics():
    # Buy at 100, fall to 50, recover to 100; costs are tiny next to the capital.
    bars = [bar(0, 100), bar(1, 100), bar(2, 50), bar(3, 100), bar(4, 100)]
    r = run(bars, script(d0="BUY"), start=DAY0, capital=D(1_000_000))
    assert r.stats["max_drawdown_pct"] == pytest.approx(-50, abs=0.1)
    assert r.stats["time_invested_pct"] == 80
    assert r.stats["win_rate_pct"] is None and r.stats["annual_return_pct"] is None  # nothing sold, under a year


# --- the API --------------------------------------------------------------------------------


@pytest.fixture
def prices(session_factory):
    bars = _random_bars(5)
    with session_scope(session_factory) as s:
        for b in bars:
            key = b.trading_date.isoformat()
            s.add(PriceHistoryDay(trading_date=key, status="imported", rows=1))
            s.add(DailyBar(exchange="NSE", symbol="SBIN", trading_date=key, open=b.open, high=b.high, low=b.low,
                           close=b.close, volume=b.volume))
    return bars


def _body(prices, **changes) -> dict:
    return {"strategy": "sma_crossover", "params": {"fast": 5, "slow": 20}, "symbol": "sbin",
            "start": prices[100].trading_date.isoformat(), "end": prices[-1].trading_date.isoformat(),
            "capital": "100000"} | changes


def test_run_list_open_and_delete_a_backtest(authed, prices):
    keys = [t["key"] for t in authed.get("/api/v1/strategies/templates").json()]
    assert keys == list(TEMPLATES)

    r = authed.post("/api/v1/backtests", json=_body(prices))
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["symbol"] == "SBIN" and made["params"] == {"fast": 5, "slow": 20}
    assert len(made["curve"]) == 300 and made["curve"][-1][1] == float(made["summary"]["final"])
    assert made["summary"]["trades"] == sum(t["exit_date"] is not None for t in made["trades"]) > 0
    assert any("luck" in w for w in made["warnings"])

    [listed] = authed.get("/api/v1/backtests").json()
    assert listed["id"] == made["id"] and "curve" not in listed
    url = f"/api/v1/backtests/{made['id']}"
    assert authed.get(url).json() == made
    assert authed.delete(url).status_code == 204 and authed.get(url).status_code == 404


def test_requests_that_cannot_run_say_why(authed, prices):
    def error(**changes):
        r = authed.post("/api/v1/backtests", json=_body(prices, **changes))
        assert r.status_code == 422
        return r.json()["detail"]

    assert "No stored prices for NOPE" in error(symbol="NOPE")
    assert "fewer days" in error(params={"fast": 30, "slow": 20})
    assert "before the end" in error(end="2020-01-01")
    assert error(capital="10") and authed.get("/api/v1/backtests").json() == []


def test_missing_history_is_disclosed(authed, prices, session_factory):
    with session_scope(session_factory) as s:
        s.get(PriceHistoryDay, prices[200].trading_date.isoformat()).status = "failed"
    warnings = " ".join(authed.post("/api/v1/backtests", json=_body(prices, start="2023-06-01")).json()["warnings"])
    assert "only start on 1 Jan 2024" in warnings
    assert "1 weekday in this period is missing" in warnings
    assert "earlier prices" in warnings


def test_backtests_need_a_login(client):
    assert client.get("/api/v1/backtests").status_code == 401
    assert client.post("/api/v1/backtests", json={}).status_code == 401
