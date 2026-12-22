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
from decimal import Decimal
from math import sqrt

from backend.backtesting.book import ZERO, Book, Outcome, Trade, affordable, paise
from backend.backtesting.costs import PAISA, charges
from backend.market_data.history import Bar
from backend.strategies.base import Signal, Strategy

TRADING_DAYS = 252
LARGE_ORDER = Decimal("0.01")  # of the day's volume: beyond this an order would move the price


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


def buy_and_hold(bar: Bar, capital: Decimal, slippage: Decimal) -> tuple[int, Decimal]:
    """The comparison: the same money put in at the first open and left there. (shares, cash left)"""
    price = paise(bar.open * (1 + slippage)) or PAISA
    qty = affordable(capital, price)
    return qty, capital - (qty * price + charges(qty * price, buy=True) if qty else ZERO)


def run(bars: Sequence[Bar], strategy: Strategy, *, start: date, capital: Decimal,
        slippage: Decimal = ZERO) -> Result:
    """`bars` oldest first, already adjusted for splits. Those before `start` only warm up the
    indicators. `slippage` is a fraction: 0.001 = 0.1%."""
    live = [b for b in bars if b.trading_date >= start]
    if not live:
        raise ValueError("No prices in the chosen period")

    hold_qty, hold_cash = buy_and_hold(live[0], capital, slippage)
    book = Book(capital, slippage)
    r = Result(capital, capital, capital, [], [], ZERO, 0)
    peak = capital
    prev: Bar | None = None

    for bar in bars:
        if bar.trading_date >= start:
            fill = book.open_day(bar, prev)
            if fill:
                r.delayed_orders += fill.outcome is Outcome.WAITING
                r.unaffordable += fill.outcome is Outcome.TOO_EXPENSIVE
                r.total_costs += fill.charges
                if fill.trade:
                    r.large_orders += fill.trade.quantity > bar.volume * LARGE_ORDER
                    if fill.outcome is Outcome.BOUGHT:
                        r.trades.append(fill.trade)
            equity = book.value(bar.close)
            peak = max(peak, equity)
            r.curve.append(Point(bar.trading_date, equity, paise(hold_cash + hold_qty * bar.close),
                                 float(equity / peak) - 1))
            r.days_held += book.position is not None
        else:
            book.order = Signal.HOLD  # nothing trades before the start, so yesterday's signal lapses
        book.decide(strategy.on_bar(bar, book.position is not None))
        prev = bar

    if book.position:
        book.position.mark(live[-1].close, live[-1].trading_date)
    r.final, r.benchmark_final = r.curve[-1].equity, r.curve[-1].benchmark
    r.stats = _stats(r)
    return r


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
