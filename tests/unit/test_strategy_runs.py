"""Paper runs: same results as a backtest, nothing lost on a restart, controls that can't cheat."""

import random
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

import pytest

from backend.backtesting.engine import run as backtest
from backend.core.database import session_scope
from backend.core.models import (
    DailyBar,
    PriceHistoryDay,
    StrategyRun,
    StrategyRunDay,
    StrategyRunEvent,
    Workspace,
)
from backend.market_data.history import Bar
from backend.strategies.runtime import RunError, RunInput, StrategyRunner, takes_effect
from backend.strategies.templates import TEMPLATES

D = Decimal
# Quick settings, so that every template trades within the test's few weeks.
QUICK = {
    "sma_crossover": {"fast": 2, "slow": 4}, "ema_crossover": {"fast": 2, "slow": 4},
    "rsi_reversal": {"period": 3, "entry": 40, "exit": 55}, "macd_crossover": {"fast": 2, "slow": 4, "signal": 2},
    "bollinger": {"period": 5, "width": 1}, "momentum": {"lookback": 5, "threshold": 1},
    "mean_reversion": {"period": 5, "deviation": 1},
}


def ist(day: date, hour: int, minute: int = 0) -> datetime:
    return (datetime.combine(day, time(hour, minute)) - timedelta(hours=5, minutes=30)).replace(tzinfo=UTC)


def weekdays(n: int, first: date = date(2024, 1, 1)) -> list[date]:
    out, d = [], first
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


def random_bars(n: int, seed: int = 7) -> list[Bar]:
    rng, price, out = random.Random(seed), 200.0, []
    for d in weekdays(n):
        o = price * (1 + rng.gauss(0, 0.01))
        price = o * (1 + rng.gauss(0, 0.02))
        out.append(flat(d, round(o, 2), round(price, 2)))
    return out


def flat(day: date, open_, close=None) -> Bar:
    o, c = D(str(open_)), D(str(open_ if close is None else close))
    return Bar("SBIN", day, o, max(o, c) + 1, min(o, c) - 1, c, 10_000_000)


@pytest.fixture
def ws(session_factory) -> str:
    with session_scope(session_factory) as s:
        w = Workspace(name="Test")
        s.add(w)
        s.flush()
        return w.id


def publish(session_factory, bars: list[Bar], status: str = "imported") -> None:
    """NSE's files for these days arrive."""
    with session_scope(session_factory) as s:
        for b in bars:
            key = b.trading_date.isoformat()
            s.merge(PriceHistoryDay(trading_date=key, status=status, rows=1))
            if status == "imported":
                s.add(DailyBar(exchange="NSE", symbol=b.symbol, trading_date=key, open=b.open, high=b.high, low=b.low,
                               close=b.close, volume=b.volume))


def begin(session_factory, ws, bars, *, key="mean_reversion", params=None, capital="100000", at=None) -> str:
    """Publish `bars` and start a run that evening."""
    publish(session_factory, bars)
    return StrategyRunner(session_factory).start(
        ws, None, RunInput(key, QUICK[key] if params is None else params, "sbin", D(capital), D("0.1")),
        now=at or ist(bars[-1].trading_date, 20))


def events(session_factory, run_id: str) -> list[tuple[str, str]]:
    with session_scope(session_factory) as s:
        return [(e.trading_date, e.kind) for e in s.query(StrategyRunEvent).filter_by(run_id=run_id)
                .order_by(StrategyRunEvent.id)]


def load(session_factory, run_id: str) -> StrategyRun:
    with session_scope(session_factory) as s:
        return s.get(StrategyRun, run_id)


@pytest.mark.parametrize("key", TEMPLATES)
def test_a_paper_run_matches_a_backtest_of_the_same_days(session_factory, ws, key):
    bars, first = random_bars(90), 40
    run_id = begin(session_factory, ws, bars[:first], key=key)
    for i in range(first, 90):
        publish(session_factory, [bars[i]])
        # A new runner each evening, as if the server restarted every day.
        assert StrategyRunner(session_factory).advance_all() == 1

    since = load(session_factory, run_id).prices_from
    expected = backtest([b for b in bars if b.trading_date.isoformat() >= since], TEMPLATES[key](QUICK[key]),
                        start=bars[first].trading_date, capital=D(100000), slippage=D("0.001"))
    with session_scope(session_factory) as s:
        days = s.query(StrategyRunDay).filter_by(run_id=run_id).order_by(StrategyRunDay.trading_date).all()
        assert [(d.trading_date, d.equity, d.benchmark) for d in days] == [
            (p.day.isoformat(), p.equity, p.benchmark) for p in expected.curve]
        assert all(d.note for d in days)
    kinds = [k for _, k in events(session_factory, run_id)]
    assert kinds.count("BOUGHT") == len(expected.trades) > 0
    assert kinds.count("SOLD") == sum(t.exit_date is not None for t in expected.trades)


def test_days_missed_during_an_outage_are_caught_up_in_order(session_factory, ws):
    bars = random_bars(60)
    a = begin(session_factory, ws, bars[:30])
    publish(session_factory, bars[30:])
    runner = StrategyRunner(session_factory)
    assert runner.oldest_day() == bars[29].trading_date
    assert runner.advance_all() == 30 and runner.advance_all() == 0
    assert load(session_factory, a).last_day == bars[-1].trading_date.isoformat()


def test_a_missing_day_holds_the_run_back_and_a_holiday_does_not(session_factory, ws):
    bars = random_bars(34)
    run_id = begin(session_factory, ws, bars[:30])
    publish(session_factory, [bars[30]], status="no_trading")
    publish(session_factory, [bars[31]])
    publish(session_factory, [bars[32]], status="failed")
    publish(session_factory, [bars[33]])
    runner = StrategyRunner(session_factory)
    assert runner.advance_all() == 1  # past the holiday, up to the failed download
    assert f"{bars[32].trading_date:%d %b %Y}" in load(session_factory, run_id).problem
    publish(session_factory, [bars[32]])
    assert runner.advance_all() == 2 and load(session_factory, run_id).problem is None


def test_a_hole_in_the_warm_up_prices_refuses_the_start(session_factory, ws):
    bars = random_bars(30)
    publish(session_factory, [bars[27]], status="failed")
    with pytest.raises(RunError, match=f"{bars[27].trading_date:%d %b %Y} are missing"):
        begin(session_factory, ws, bars[:27] + bars[28:])


# --- controls: nobody gets to act on a price they already know ------------------------------


def test_changes_apply_from_the_next_open():
    day = date(2024, 3, 5)
    assert takes_effect(ist(day, 9, 14)) == day
    assert takes_effect(ist(day, 9, 15)) == day + timedelta(days=1)
    assert takes_effect(ist(day, 23)) == day + timedelta(days=1)


# Mean reversion over 5 days, 10%: a fall to 80 buys at the next open; a return to 100 sells.
DIP = {"period": 5, "deviation": 10}


def path(*closes) -> list[Bar]:
    return [flat(d, c) for d, c in zip(weekdays(len(closes)), closes, strict=True)]


def test_an_order_from_the_starting_evening_fills_the_next_morning(session_factory, ws):
    bars = path(100, 100, 100, 100, 100, 80, 82)
    run_id = begin(session_factory, ws, bars[:6], params=DIP)
    assert load(session_factory, run_id).book["order"] == "BUY"
    publish(session_factory, bars[6:])
    StrategyRunner(session_factory).advance_all()
    assert events(session_factory, run_id)[-1] == (bars[6].trading_date.isoformat(), "BOUGHT")


def test_starting_after_the_open_does_not_trade_that_morning(session_factory, ws):
    bars = path(100, 100, 100, 100, 100, 80, 82, 81)
    noon = ist(bars[6].trading_date, 12)
    run_id = begin(session_factory, ws, bars[:6], params=DIP, at=noon)
    publish(session_factory, bars[6:])
    StrategyRunner(session_factory).advance_all()
    # The 9:15 price was already known at noon. That evening it still wanted to buy, so it did next day.
    assert events(session_factory, run_id)[1:] == [(bars[7].trading_date.isoformat(), "BOUGHT")]


def test_a_pause_keeps_the_morning_trade_and_skips_the_next(session_factory, ws):
    bars = path(100, 100, 100, 100, 100, 80, 82, 110, 111, 112)
    run_id = begin(session_factory, ws, bars[:6], params=DIP)
    runner = StrategyRunner(session_factory)
    runner.pause(ws, None, run_id, now=ist(bars[6].trading_date, 14))  # after that morning's purchase
    publish(session_factory, bars[6:9])
    runner.advance_all()
    got = events(session_factory, run_id)
    assert (bars[6].trading_date.isoformat(), "BOUGHT") in got
    assert got[-1] == (bars[8].trading_date.isoformat(), "SKIPPED")  # the sale it wanted, while paused
    assert load(session_factory, run_id).book["position"]

    runner.resume(ws, None, run_id, now=ist(bars[8].trading_date, 20))
    publish(session_factory, bars[9:])
    runner.advance_all()
    assert events(session_factory, run_id)[-1] == (bars[9].trading_date.isoformat(), "SOLD")


def test_pausing_and_resuming_the_same_evening_changes_nothing(session_factory, ws):
    bars = path(100, 100, 100, 100, 100, 80, 82)
    run_id = begin(session_factory, ws, bars[:6], params=DIP)
    runner, evening = StrategyRunner(session_factory), ist(bars[5].trading_date, 21)
    runner.pause(ws, None, run_id, now=evening)
    runner.resume(ws, None, run_id, now=evening)
    publish(session_factory, bars[6:])
    runner.advance_all()
    assert events(session_factory, run_id)[-1][1] == "BOUGHT"


def test_stopping_sells_at_the_next_open_then_ends(session_factory, ws):
    bars = path(100, 100, 100, 100, 100, 80, 82, 84, 86)
    run_id = begin(session_factory, ws, bars[:6], params=DIP)
    runner = StrategyRunner(session_factory)
    with pytest.raises(RunError, match="Stop the strategy"):
        runner.delete(ws, None, run_id)
    publish(session_factory, [bars[6]])
    runner.advance_all()
    runner.stop(ws, None, run_id, now=ist(bars[6].trading_date, 20))
    assert load(session_factory, run_id).status == "stopping"
    publish(session_factory, bars[7:])
    assert runner.advance_all() == 1  # nothing after the day it ended
    run = load(session_factory, run_id)
    assert run.status == "stopped" and run.book["position"] is None and D(run.book["cash"]) == run.equity
    assert [k for _, k in events(session_factory, run_id)][-3:] == ["STOPPING", "SOLD", "STOPPED"]
    runner.delete(ws, None, run_id)
    assert load(session_factory, run_id) is None and events(session_factory, run_id) == []


def test_stopping_with_nothing_held_ends_at_once(session_factory, ws):
    run_id = begin(session_factory, ws, path(*[100] * 8), params=DIP)
    StrategyRunner(session_factory).stop(ws, None, run_id, now=ist(weekdays(8)[-1], 20))
    assert load(session_factory, run_id).status == "stopped"


def test_a_split_while_holding_keeps_the_value(session_factory, ws):
    bars = [*path(100, 100, 100, 100, 100, 80, 80), flat(weekdays(8)[7], 16)]  # 5-for-1
    run_id = begin(session_factory, ws, bars[:6], params=DIP)
    runner = StrategyRunner(session_factory)
    publish(session_factory, [bars[6]])
    runner.advance_all()
    before = load(session_factory, run_id)
    publish(session_factory, [bars[7]])
    runner.advance_all()
    after = load(session_factory, run_id)
    assert after.book["position"]["quantity"] == 5 * before.book["position"]["quantity"]
    assert after.equity == before.equity and after.benchmark == before.benchmark
    assert events(session_factory, run_id)[-1][1] == "SPLIT"


def test_one_broken_run_does_not_hold_up_the_others(session_factory, ws):
    bars = random_bars(31)
    broken = begin(session_factory, ws, bars[:30])
    fine = StrategyRunner(session_factory).start(
        ws, None, RunInput("bollinger", QUICK["bollinger"], "SBIN", D(1000), D(0)), now=ist(bars[29].trading_date, 20))
    with session_scope(session_factory) as s:
        s.get(StrategyRun, broken).strategy = "gone"
    publish(session_factory, bars[30:])
    assert StrategyRunner(session_factory).advance_all() == 1
    assert load(session_factory, fine).last_day == bars[30].trading_date.isoformat()
    assert "went wrong" in load(session_factory, broken).problem


# --- the API --------------------------------------------------------------------------------


BODY = {"strategy": "mean_reversion", "params": DIP, "symbol": "SBIN", "capital": "50000"}
URL = "/api/v1/strategies/runs"


def recent(n: int) -> list[Bar]:
    """n weekdays of prices ending yesterday or before, with a dip on the last."""
    days, d = [], datetime.now(UTC).date() - timedelta(days=1)
    while len(days) < n:
        if d.weekday() < 5:
            days.append(d)
        d -= timedelta(days=1)
    return [flat(d, 80 if i == n - 1 else 100) for i, d in enumerate(reversed(days))]


def test_start_watch_pause_and_stop_over_the_api(authed, session_factory):
    assert authed.post(URL, json=BODY).status_code == 422  # no prices yet
    publish(session_factory, recent(10))
    r = authed.post(URL, json=BODY)
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["status"] == "running" and made["next_order"] == "BUY" and made["position"] is None
    assert [e["kind"] for e in made["events"]] == ["STARTED"] and made["days"] == []
    one = f"{URL}/{made['id']}"
    assert [x["id"] for x in authed.get(URL).json()] == [made["id"]]

    assert authed.delete(one).status_code == 422
    assert authed.post(f"{one}/pause").json()["next_order"] == "HOLD"
    assert authed.post(f"{one}/pause").status_code == 422
    assert authed.post(f"{one}/resume").json()["status"] == "running"
    assert authed.post(f"{one}/explode").status_code == 422
    assert authed.post(f"{one}/stop").json()["status"] == "stopping"  # its purchase might still go through
    assert authed.get(f"{URL}/nope").status_code == 404
    actions = {e["action"] for e in authed.get("/api/v1/audit").json()}
    assert {"strategy.started", "strategy.paused", "strategy.resumed", "strategy.stopped"} <= actions


def test_refusals_say_why(authed, session_factory):
    publish(session_factory, recent(10))

    def error(**changes):
        r = authed.post(URL, json=BODY | changes)
        assert r.status_code == 422
        return r.json()["detail"]

    assert "no recent prices for NOPE" in error(symbol="NOPE")
    assert "need 50 days" in error(params={})
    assert "whole number" in error(params={"period": 5.5})


def test_the_emergency_stop_pauses_every_run(authed, session_factory):
    publish(session_factory, recent(10))
    one = f"{URL}/{authed.post(URL, json=BODY).json()['id']}"
    authed.post("/api/v1/risk/emergency-stop", json={"engaged": True})
    run = authed.get(one).json()
    assert run["status"] == "paused" and run["events"][0]["detail"] == "Emergency stop"
    assert "emergency stop" in authed.post(f"{one}/resume").json()["detail"].lower()
    assert authed.post(URL, json=BODY).status_code == 422
    authed.post("/api/v1/risk/emergency-stop", json={"engaged": False})
    assert authed.get(one).json()["status"] == "paused"  # releasing it doesn't restart anything
    assert authed.post(f"{one}/resume").json()["status"] == "running"


def test_the_evening_cycle_moves_runs_on(authed, runtime, session_factory):
    import httpx

    from backend.api.main import daily_prices_cycle

    bars = recent(12)
    publish(session_factory, bars[:10])
    run_id = begin_at(runtime, authed, bars[9])
    runtime.http = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(503)))
    runtime._history.sleep = lambda _: None
    publish(session_factory, bars[10:])  # already stored: a failing NSE must not stop them being used
    daily_prices_cycle(runtime)
    assert load(session_factory, run_id).last_day == bars[-1].trading_date.isoformat()


def begin_at(runtime, authed, bar: Bar) -> str:
    with session_scope(runtime.session_factory) as s:
        workspace_id = s.query(Workspace).one().id
    return runtime.strategies.start(workspace_id, None, RunInput("mean_reversion", DIP, "SBIN", D(1000), D(0)),
                                    now=ist(bar.trading_date, 20))


def test_runs_need_a_login(client):
    assert client.get(URL).status_code == 401
    assert client.post(URL, json=BODY).status_code == 401
