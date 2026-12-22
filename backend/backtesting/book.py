"""One strategy's pretend money: its cash, what it holds, and the order waiting for the next open.

Backtests and paper runs both trade through this class, so a paper run follows exactly the rules
its backtest did. See engine.py for what those rules are.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from fractions import Fraction

from backend.backtesting.costs import PAISA, charges
from backend.market_data.history import Bar
from backend.strategies.base import Signal

ZERO = Decimal(0)


def paise(x: Decimal) -> Decimal:
    return x.quantize(PAISA, ROUND_HALF_UP)


def affordable(cash: Decimal, price: Decimal) -> int:
    """The most whole shares `cash` buys once charges are paid."""
    lo, hi = 0, int(cash / price)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        value = mid * price
        lo, hi = (mid, hi) if value + charges(value, buy=True) <= cash else (lo, mid - 1)
    return lo


def split_shares(quantity: int, ratio: Fraction, price: Decimal) -> tuple[int, Decimal]:
    """Shares held after a split or bonus, and the cash paid for any fraction of a share.
    `ratio` is new price / old price, so 1/10 turns 5 shares into 50."""
    exact = Fraction(quantity) / ratio
    whole = int(exact)
    left = exact - whole
    return whole, paise(price * left.numerator / left.denominator)


@dataclass
class Trade:
    entry_date: date
    entry_price: Decimal
    quantity: int
    costs: Decimal
    exit_date: date | None = None  # None: still held
    exit_price: Decimal | None = None
    pnl: Decimal = ZERO  # after all charges; for an open trade, at the last price it was valued
    return_pct: float = 0.0
    days: int = 0

    def mark(self, price: Decimal, day: date) -> None:
        self.pnl = paise(self.quantity * (price - self.entry_price) - self.costs)
        self.return_pct = float(self.pnl / (self.quantity * self.entry_price)) * 100
        self.days = (day - self.entry_date).days


class Outcome(StrEnum):
    BOUGHT = "BOUGHT"
    SOLD = "SOLD"
    WAITING = "WAITING"  # the stock was locked at its circuit limit; the order stays
    TOO_EXPENSIVE = "TOO_EXPENSIVE"  # not enough cash for one share; the order is dropped


@dataclass(frozen=True)
class Fill:
    outcome: Outcome
    trade: Trade | None = None
    price: Decimal = ZERO
    charges: Decimal = ZERO


def _locked(bar: Bar, prev: Bar | None, *, buy: bool) -> bool:
    """One price all day, moved against us: no sellers at the upper limit, no buyers at the lower."""
    if prev is None or bar.high != bar.low:
        return False
    return bar.open > prev.close if buy else bar.open < prev.close


@dataclass
class Book:
    cash: Decimal
    slippage: Decimal = ZERO  # a fraction: 0.001 = 0.1%
    position: Trade | None = None
    order: Signal = Signal.HOLD  # decided after the last close, to fill at the next open

    def open_day(self, bar: Bar, prev: Bar | None) -> Fill | None:
        """Fill the waiting order, if there is one, at this day's open."""
        if self.order is Signal.HOLD:
            return None
        buy = self.order is Signal.BUY
        if _locked(bar, prev, buy=buy):
            return Fill(Outcome.WAITING)
        self.order = Signal.HOLD
        if buy:
            return self._buy(bar)
        return self._sell(bar) if self.position else None

    def _buy(self, bar: Bar) -> Fill:
        price = paise(bar.open * (1 + self.slippage)) or PAISA
        qty = affordable(self.cash, price)
        if not qty:
            return Fill(Outcome.TOO_EXPENSIVE, price=price)
        fee = charges(qty * price, buy=True)
        self.cash -= qty * price + fee
        self.position = Trade(bar.trading_date, price, qty, fee)
        return Fill(Outcome.BOUGHT, self.position, price, fee)

    def _sell(self, bar: Bar) -> Fill:
        t = self.position
        assert t is not None
        price = paise(bar.open * (1 - self.slippage)) or PAISA
        fee = charges(t.quantity * price, buy=False)
        self.cash += t.quantity * price - fee
        t.costs += fee
        t.exit_date, t.exit_price = bar.trading_date, price
        t.mark(price, bar.trading_date)
        self.position = None
        return Fill(Outcome.SOLD, t, price, fee)

    def decide(self, signal: Signal) -> None:
        """Turn the strategy's answer after the close into tomorrow's order."""
        if signal is (Signal.SELL if self.position else Signal.BUY):
            self.order = signal
        elif signal is not Signal.HOLD:
            self.order = Signal.HOLD  # the opposite signal cancels an order still waiting

    def split(self, ratio: Fraction, price: Decimal) -> None:
        """The held shares were split (or a bonus issued) this morning; `price` is the new price."""
        t = self.position
        if t is None:
            return
        cost = t.quantity * t.entry_price
        quantity, extra = split_shares(t.quantity, ratio, price)
        if not quantity:  # a consolidation left less than one share: it is paid out in cash
            self.cash, self.position = self.cash + extra, None
            return
        self.cash += extra
        t.quantity, t.entry_price = quantity, (cost / quantity).quantize(Decimal("0.0001"))

    def value(self, close: Decimal) -> Decimal:
        return paise(self.cash + (self.position.quantity * close if self.position else ZERO))
