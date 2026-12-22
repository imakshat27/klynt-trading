"""Replay past daily prices through a strategy, as if it had been running then.

The rules that keep the result honest:
- The strategy sees a day only after its close, and the order fills at the NEXT day's open. Filling
  at the close that triggered the signal would be trading on a price nobody had yet.
- Buys fill a little above the open and sells a little below it (slippage).
- Every order pays real delivery charges (costs.py).
- A stock locked at its circuit limit can't be traded; the order waits for the next day.
- Whole shares only, bought with the cash there is. No borrowing and no short selling.

Pure calculation: no database, no network. Money is Decimal; statistics are floats.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from math import sqrt

from backend.backtesting.costs import PAISA, charges
from backend.market_data.history import Bar
from backend.strategies.base import Signal, Strategy

ZERO = Decimal(0)
TRADING_DAYS = 252
LARGE_ORDER = Decimal("0.01")  # of the day's volume: beyond this an order would move the price


@dataclass
class Trade:
    entry_date: date
    entry_price: Decimal
    quantity: int
    costs: Decimal
    exit_date: date | None = None  # None: still held when the backtest ended
    exit_price: Decimal | None = None
    pnl: Decimal = ZERO  # after all charges; for an open trade, valued at the last close
    return_pct: float = 0.0
    days: int = 0


@dataclass(frozen=True)
class Point:
    day: date
    equity: Decimal
    benchmark: Decimal
    drawdown: float  # -0.12 = 12% below the highest value so far


@dataclass
class Result:
    capital: Decimal
    final: Decimal
    benchmark_final: Decimal
    curve: list[Point]
    trades: list[Trade]
    total_costs: Decimal
    days_held: int
    large_orders: int = 0  # orders over 1% of the day's volume
    delayed_orders: int = 0  # days an order waited because the stock was locked at its limit
    unaffordable: int = 0  # buy signals with too little cash for one share
    stats: dict[str, float | None] = field(default_factory=dict)


def affordable(cash: Decimal, price: Decimal) -> int:
    """The most whole shares `cash` buys once charges are paid."""
    lo, hi = 0, int(cash / price)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        value = mid * price
        lo, hi = (mid, hi) if value + charges(value, buy=True) <= cash else (lo, mid - 1)
    return lo


def _paise(x: Decimal) -> Decimal:
    return x.quantize(PAISA, ROUND_HALF_UP)


def _locked(bar: Bar, prev: Bar | None, *, buy: bool) -> bool:
    """One price all day, moved against us: no sellers at the upper limit, no buyers at the lower."""
    if prev is None or bar.high != bar.low:
        return False
    return bar.open > prev.close if buy else bar.open < prev.close


def run(bars: Sequence[Bar], strategy: Strategy, *, start: date, capital: Decimal,
        slippage: Decimal = ZERO) -> Result:
    """`bars` oldest first, already adjusted for splits. Those before `start` only warm up the
    indicators. `slippage` is a fraction: 0.001 = 0.1%."""
    live = [b for b in bars if b.trading_date >= start]
    if not live:
        raise ValueError("No prices in the chosen period")

    # Buy and hold: the same money, put in on day one and left there.
    first_price = _paise(live[0].open * (1 + slippage)) or PAISA
    hold_qty = affordable(capital, first_price)
    hold_cash = capital - hold_qty * first_price
    if hold_qty:
        hold_cash -= charges(hold_qty * first_price, buy=True)

    cash, position = capital, None  # position: the open Trade
    trades: list[Trade] = []
    curve: list[Point] = []
    r = Result(capital, capital, capital, curve, trades, ZERO, 0)
    peak = capital
    order = Signal.HOLD  # decided after yesterday's close, to fill at today's open
    prev: Bar | None = None

    for bar in bars:
        if bar.trading_date >= start:
            if order is not Signal.HOLD and _locked(bar, prev, buy=order is Signal.BUY):
                r.delayed_orders += 1  # `order` stays, for tomorrow
            elif order is Signal.BUY:
                order = Signal.HOLD
                price = _paise(bar.open * (1 + slippage)) or PAISA
                qty = affordable(cash, price)
                if qty:
                    fee = charges(qty * price, buy=True)
                    cash -= qty * price + fee
                    r.total_costs += fee
                    r.large_orders += qty > bar.volume * LARGE_ORDER
                    position = Trade(bar.trading_date, price, qty, fee)
                    trades.append(position)
                else:
                    r.unaffordable += 1
            elif order is Signal.SELL and position:
                order = Signal.HOLD
                price = _paise(bar.open * (1 - slippage)) or PAISA
                fee = charges(position.quantity * price, buy=False)
                cash += position.quantity * price - fee
                r.total_costs += fee
                r.large_orders += position.quantity > bar.volume * LARGE_ORDER
                position.costs += fee
                position.exit_date = bar.trading_date
                _value(position, price, bar.trading_date)
                position = None

            equity = _paise(cash + (position.quantity * bar.close if position else ZERO))
            peak = max(peak, equity)
            curve.append(Point(bar.trading_date, equity, _paise(hold_cash + hold_qty * bar.close),
                               float(equity / peak) - 1))
            r.days_held += position is not None
        else:
            order = Signal.HOLD  # nothing trades before the start, so yesterday's signal lapses

        signal = strategy.on_bar(bar, position is not None)
        wanted = Signal.SELL if position else Signal.BUY
        if signal is wanted:
            order = signal
        elif signal is not Signal.HOLD:
            order = Signal.HOLD  # the opposite signal cancels an order still waiting
        prev = bar

    if position:
        _value(position, live[-1].close, live[-1].trading_date)
    r.final, r.benchmark_final = curve[-1].equity, curve[-1].benchmark
    r.stats = _stats(r)
    return r


def _value(t: Trade, price: Decimal, day: date) -> None:
    if t.exit_date:
        t.exit_price = price
    t.pnl = _paise(t.quantity * (price - t.entry_price) - t.costs)
    t.return_pct = float(t.pnl / (t.quantity * t.entry_price)) * 100
    t.days = (day - t.entry_date).days


def _stats(r: Result) -> dict[str, float | None]:
    closed = [t for t in r.trades if t.exit_date]
    wins = [t.pnl for t in closed if t.pnl > 0]
    losses = [-t.pnl for t in closed if t.pnl <= 0]
    values = [float(r.capital), *(float(p.equity) for p in r.curve)]
    daily = [b / a - 1 for a, b in zip(values, values[1:], strict=False) if a > 0]
    mean = sum(daily) / len(daily)
    sd = sqrt(sum((d - mean) ** 2 for d in daily) / (len(daily) - 1)) if len(daily) > 1 else 0.0
    years = (r.curve[-1].day - r.curve[0].day).days / 365.25
    hold_values = [float(r.capital), *(float(p.benchmark) for p in r.curve)]
    growth = float(r.final / r.capital)
    return {
        "return_pct": (growth - 1) * 100,
        "benchmark_return_pct": (float(r.benchmark_final / r.capital) - 1) * 100,
        # Per year, compounded. Under a year it would blow a small move out of proportion.
        "annual_return_pct": (growth ** (1 / years) - 1) * 100 if years >= 1 and growth > 0 else None,
        "max_drawdown_pct": min(p.drawdown for p in r.curve) * 100,
        "benchmark_max_drawdown_pct": _max_drawdown(hold_values) * 100,
        "win_rate_pct": len(wins) / len(closed) * 100 if closed else None,
        "profit_factor": float(sum(wins) / sum(losses)) if losses and sum(losses) else None,
        # Return per unit of day-to-day swing, over cash earning nothing.
        "sharpe": mean / sd * sqrt(TRADING_DAYS) if sd > 0 and len(daily) >= 60 else None,
        "time_invested_pct": r.days_held / len(r.curve) * 100,
    }


def _max_drawdown(values: list[float]) -> float:
    peak, worst = values[0], 0.0
    for v in values:
        peak = max(peak, v)
        worst = min(worst, v / peak - 1)
    return worst
