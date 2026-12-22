"""Indicators against hand-worked numbers, and what each template does with a simple price path."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from backend.market_data.history import Bar
from backend.strategies.base import ParamError, Signal
from backend.strategies.indicators import Bollinger, Cross, Ema, Rsi, Sma
from backend.strategies.templates import TEMPLATES


def bar(i: int, close: float) -> Bar:
    c = Decimal(str(close))
    return Bar("X", date(2024, 1, 1) + timedelta(days=i), c, c, c, c, 1_000_000)


def signals(key: str, params: dict, closes: list[float]) -> list[Signal]:
    """Run a template, assuming each buy or sell happens."""
    s, holding, out = TEMPLATES[key](params), False, []
    for i, c in enumerate(closes):
        sig = s.on_bar(bar(i, c), holding)
        holding = sig is Signal.BUY or (holding and sig is not Signal.SELL)
        out.append(sig)
    return out


def test_moving_averages():
    sma, ema = Sma(3), Ema(3)
    assert [sma.update(p) for p in (1, 2, 3, 7)] == [None, None, 2, 4]
    assert [ema.update(p) for p in (1, 2, 3, 7)] == [None, None, 2, 4.5]  # 2 + 0.5 x (7 - 2)


def test_rsi_by_hand():
    rsi = Rsi(2)
    # Changes +2, -1: average gain 1, average loss 0.5, so 100 x 1 / 1.5. Then +1: 1 and 0.25.
    assert [rsi.update(p) for p in (10, 12, 11, 12)] == [None, None, pytest.approx(200 / 3), pytest.approx(80)]
    flat = Rsi(2)
    assert [flat.update(5) for _ in range(3)][-1] == 50


def test_bollinger_and_cross():
    b = Bollinger(2, 2)
    assert b.update(1) is None and b.update(3) == (0, 2, 4)  # average 2, standard deviation 1
    c = Cross()
    # The first side isn't a cross, touching isn't a cross, and each cross is reported once.
    assert [c.update(a, 5) for a in (4, 5, 6, 7, 3)] == [0, 0, 1, 0, -1]


def test_crossover_buys_the_turn_up_and_sells_the_turn_down():
    got = signals("sma_crossover", {"fast": 2, "slow": 3}, [10, 9, 8, 7, 9, 11, 10, 7])
    # On the fifth day the two averages are exactly equal (8), which isn't a cross yet.
    assert got == [Signal.HOLD] * 5 + [Signal.BUY, Signal.HOLD, Signal.SELL]


def test_mean_reversion_buys_the_dip_and_sells_at_the_average():
    got = signals("mean_reversion", {"period": 5, "deviation": 10}, [100] * 5 + [80, 85, 100])
    assert got == [Signal.HOLD] * 5 + [Signal.BUY, Signal.HOLD, Signal.SELL]


def test_momentum_buys_strength_and_sells_when_the_gain_is_gone():
    got = signals("momentum", {"lookback": 5, "threshold": 10}, [100] * 5 + [105, 112, 110, 99])
    assert got == [Signal.HOLD] * 6 + [Signal.BUY, Signal.HOLD, Signal.SELL]


def test_rsi_and_bollinger_buy_a_sharp_fall_and_sell_the_bounce():
    closes = [100 + (i % 2) for i in range(30)] + [90, 80, 95, 110, 120]
    for key in ("rsi_reversal", "bollinger"):
        got = [s for s in signals(key, {}, closes) if s is not Signal.HOLD]
        assert got == [Signal.BUY, Signal.SELL], key


@pytest.mark.parametrize("key", TEMPLATES)
def test_every_template_runs_on_its_defaults_and_explains_itself(key):
    t = TEMPLATES[key]
    assert t.key == key and t.summary and t.idea and t.weakness and t().warmup() > 0
    assert set(signals(key, {}, [100.0] * 400)) == {Signal.HOLD}  # a flat price gives no reason to trade


@pytest.mark.parametrize(("key", "params", "says"), [
    ("sma_crossover", {"fast": 50, "slow": 20}, "fewer days"),
    ("sma_crossover", {"fast": 1}, "between 2 and 200"),
    ("sma_crossover", {"fast": 2.5}, "whole number"),
    ("rsi_reversal", {"entry": 60, "exit": 50}, "lower than"),
    ("rsi_reversal", {"entry": float("nan")}, "between"),
    ("momentum", {"stop": 5}, "Unknown setting"),
])
def test_bad_settings_are_explained(key, params, says):
    with pytest.raises(ParamError, match=says):
        TEMPLATES[key](params)
