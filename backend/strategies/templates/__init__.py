"""The built-in strategies. Being listed here doesn't mean a strategy makes money.

All of them are long-only (buy, later sell; no short selling) and use daily closes. Opening-range
breakout and VWAP from the PRD need minute-by-minute prices, so they aren't here.
"""

from __future__ import annotations

from collections import deque

from backend.market_data.history import Bar
from backend.strategies.base import Param, ParamError, Signal, Strategy
from backend.strategies.indicators import Bollinger, Cross, Ema, Rsi, Sma

_CROSS = {1: Signal.BUY, -1: Signal.SELL, 0: Signal.HOLD}


def _versus(a_name: str, a: float | None, b_name: str, b: float | None) -> str:
    if a is None or b is None:
        return ""
    return f"{a_name} {a:,.2f} is {'above' if a > b else 'below' if a < b else 'equal to'} the {b_name}, {b:,.2f}"


class _Crossover(Strategy):
    average: type[Sma] | type[Ema]

    def check(self) -> None:
        if self.p["fast"] >= self.p["slow"]:
            raise ParamError("The fast average must use fewer days than the slow one")

    def setup(self) -> None:
        self.fast, self.slow, self.cross = self.average(self.p["fast"]), self.average(self.p["slow"]), Cross()

    def on_bar(self, bar: Bar, holding: bool) -> Signal:
        c = float(bar.close)
        fast, slow = self.fast.update(c), self.slow.update(c)
        self.note = _versus("Fast average", fast, "slow average", slow)
        return _CROSS[self.cross.update(fast, slow)]


class SmaCrossover(_Crossover):
    key, name, average = "sma_crossover", "SMA crossover", Sma
    summary = "Buy when the fast average crosses above the slow one. Sell when it crosses back below."
    idea = "Follows trends: a rising short-term average suggests the price has turned upwards."
    weakness = "Loses in sideways markets, where the averages keep crossing and each cross costs money."
    params = (
        Param("fast", "Fast average", 20, 2, 200, "Reacts quickly to new prices", "days"),
        Param("slow", "Slow average", 50, 3, 400, "Shows the longer trend", "days"),
    )

    def warmup(self) -> int:
        return int(self.p["slow"]) + 1


class EmaCrossover(_Crossover):
    key, name, average = "ema_crossover", "EMA crossover", Ema
    summary = "Like the SMA crossover, but the averages give recent prices more weight."
    idea = "Follows trends and reacts sooner than plain averages."
    weakness = "Reacting sooner also means more false starts in sideways markets."
    params = (
        Param("fast", "Fast average", 9, 2, 200, "Reacts quickly to new prices", "days"),
        Param("slow", "Slow average", 21, 3, 400, "Shows the longer trend", "days"),
    )

    def warmup(self) -> int:
        return int(self.p["slow"]) * 4  # an EMA's starting point takes a few lengths to fade


class RsiReversal(Strategy):
    key, name = "rsi_reversal", "RSI reversal"
    summary = "Buy when RSI falls below the entry level. Sell when it rises above the exit level."
    idea = "RSI runs from 0 to 100. A low reading means the price fell hard and may bounce."
    weakness = "In a long decline RSI stays low while the price keeps falling, so it buys too early."
    params = (
        Param("period", "RSI length", 14, 2, 100, "Days of price moves to measure", "days"),
        Param("entry", "Buy below", 30, 1, 60, "Lower means rarer, more extreme entries", whole=False),
        Param("exit", "Sell above", 55, 20, 99, "Higher holds on for a bigger bounce", whole=False),
    )

    def check(self) -> None:
        if self.p["entry"] >= self.p["exit"]:
            raise ParamError("The buy level must be lower than the sell level")

    def setup(self) -> None:
        self.rsi = Rsi(int(self.p["period"]))

    def warmup(self) -> int:
        return int(self.p["period"]) * 8

    def on_bar(self, bar: Bar, holding: bool) -> Signal:
        rsi = self.rsi.update(float(bar.close))
        if rsi is None:
            return Signal.HOLD
        self.note = f"RSI {rsi:.1f}"
        if holding:
            return Signal.SELL if rsi > self.p["exit"] else Signal.HOLD
        return Signal.BUY if rsi < self.p["entry"] else Signal.HOLD


class MacdCrossover(Strategy):
    key, name = "macd_crossover", "MACD crossover"
    summary = "Buy when the MACD line crosses above its signal line. Sell when it crosses back below."
    idea = "MACD is a fast average minus a slow one. Crossing its own average hints momentum is building."
    weakness = "Trades often, so costs add up, and it whipsaws when the price goes nowhere."
    params = (
        Param("fast", "Fast average", 12, 2, 100, "The quicker of the two averages", "days"),
        Param("slow", "Slow average", 26, 3, 200, "The slower of the two averages", "days"),
        Param("signal", "Signal line", 9, 2, 100, "Smooths the MACD line", "days"),
    )

    def check(self) -> None:
        if self.p["fast"] >= self.p["slow"]:
            raise ParamError("The fast average must use fewer days than the slow one")

    def setup(self) -> None:
        self.fast, self.slow = Ema(int(self.p["fast"])), Ema(int(self.p["slow"]))
        self.signal, self.cross = Ema(int(self.p["signal"])), Cross()

    def warmup(self) -> int:
        return int(self.p["slow"]) * 4 + int(self.p["signal"])

    def on_bar(self, bar: Bar, holding: bool) -> Signal:
        c = float(bar.close)
        fast, slow = self.fast.update(c), self.slow.update(c)
        if fast is None or slow is None:
            return Signal.HOLD
        macd = fast - slow
        signal = self.signal.update(macd)
        self.note = _versus("MACD", macd, "signal line", signal)
        return _CROSS[self.cross.update(macd, signal)]


class BollingerReversal(Strategy):
    key, name = "bollinger", "Bollinger Bands"
    summary = "Buy when the price closes below the lower band. Sell when it closes above the average."
    idea = "The bands mark how far the price usually strays. Outside them, it often drifts back."
    weakness = "A real collapse also starts with a close below the lower band."
    params = (
        Param("period", "Average length", 20, 5, 200, "Days in the middle line", "days"),
        Param("width", "Band width", 2, 0.5, 5, "Standard deviations from the average", whole=False),
    )

    def setup(self) -> None:
        self.bands = Bollinger(int(self.p["period"]), self.p["width"])

    def warmup(self) -> int:
        return int(self.p["period"])

    def on_bar(self, bar: Bar, holding: bool) -> Signal:
        c = float(bar.close)
        bands = self.bands.update(c)
        if bands is None:
            return Signal.HOLD
        lower, middle, _ = bands
        self.note = f"Close {c:,.2f}, lower band {lower:,.2f}, average {middle:,.2f}"
        if holding:
            return Signal.SELL if c > middle else Signal.HOLD
        return Signal.BUY if c < lower else Signal.HOLD


class Momentum(Strategy):
    key, name = "momentum", "Momentum"
    summary = "Buy when the price has risen by the threshold over the lookback. Sell when that gain is gone."
    idea = "Stocks that have been rising have often kept rising for a while."
    weakness = "Buys after the rise, so a sudden reversal hands back the gain."
    params = (
        Param("lookback", "Lookback", 60, 5, 300, "How far back to compare the price", "days"),
        Param("threshold", "Buy after a rise of", 10, 0.5, 100, "Higher waits for stronger trends", "%", whole=False),
    )

    def setup(self) -> None:
        self.closes: deque[float] = deque(maxlen=int(self.p["lookback"]) + 1)

    def warmup(self) -> int:
        return int(self.p["lookback"]) + 1

    def on_bar(self, bar: Bar, holding: bool) -> Signal:
        self.closes.append(float(bar.close))
        if len(self.closes) < self.closes.maxlen:
            return Signal.HOLD
        gain = (self.closes[-1] / self.closes[0] - 1) * 100
        self.note = f"{gain:+.1f}% over {self.p['lookback']} days"
        if holding:
            return Signal.SELL if gain < 0 else Signal.HOLD
        return Signal.BUY if gain >= self.p["threshold"] else Signal.HOLD


class MeanReversion(Strategy):
    key, name = "mean_reversion", "Mean reversion"
    summary = "Buy when the price is the chosen percentage below its average. Sell once it is back at the average."
    idea = "Prices that stray far from their average tend to come back to it."
    weakness = "Sometimes it's the average that comes down to the price. There is no stop-loss."
    params = (
        Param("period", "Average length", 50, 5, 300, "Days in the average", "days"),
        Param("deviation", "Buy when below by", 8, 0.5, 60, "Higher means rarer, deeper dips", "%", whole=False),
    )

    def setup(self) -> None:
        self.sma = Sma(int(self.p["period"]))

    def warmup(self) -> int:
        return int(self.p["period"])

    def on_bar(self, bar: Bar, holding: bool) -> Signal:
        c = float(bar.close)
        avg = self.sma.update(c)
        if avg is None:
            return Signal.HOLD
        self.note = f"Close {c:,.2f} is {(c / avg - 1) * 100:+.1f}% from its average, {avg:,.2f}"
        if holding:
            return Signal.SELL if c >= avg else Signal.HOLD
        return Signal.BUY if c <= avg * (1 - self.p["deviation"] / 100) else Signal.HOLD


TEMPLATES: dict[str, type[Strategy]] = {
    t.key: t for t in (SmaCrossover, EmaCrossover, RsiReversal, MacdCrossover, BollingerReversal, Momentum,
                       MeanReversion)
}
