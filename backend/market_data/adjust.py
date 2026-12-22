"""Correct daily prices for stock splits and bonus issues.

NSE's bhavcopy has raw prices. When Nestle split each share into ten (5 Jan 2024) its price went
from 27,116 to 2,754 overnight. Nobody lost money: they held ten times the shares. Left alone, a
backtest would see a 90% crash. The fix is "back-adjusting": scale every earlier price by the
split's ratio so the series is continuous.

NSE's files don't say when a split or bonus happened, so Klynt infers it: the open falls (or, for
a consolidation, jumps) to within 7% of a ratio that splits and bonuses use, such as 1/2 or 1/10.
Falls of less than about 28% overnight are never adjusted, because a real fall can look the same;
they are reported so a person can check. Across a long hole in the stored prices nothing is inferred
either: over months a price can halve or double by itself. Dividends and demergers are not adjusted.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from fractions import Fraction

from backend.market_data.history import Bar

# New price / old price. 1/2 is a 1:1 bonus or a 2-for-1 split; 2/3 is a 1:2 bonus.
RATIOS = [Fraction(*r) for r in ((2, 3), (1, 2), (2, 5), (1, 3), (1, 4), (1, 5), (1, 6), (1, 8), (1, 10),
                                 (1, 20), (1, 100), (2, 1), (5, 1), (10, 1))]
TOLERANCE = 0.07
UNUSUAL_FALL, UNUSUAL_RISE = 0.88, 1.25
MAX_DAYS_APART = 10  # a long holiday weekend at most; further apart is a hole in the data
MIN_PRICE = 2  # rupees: below this a single 5-paise tick can look like a split


@dataclass(frozen=True)
class Adjustment:
    day: date  # first day at the new price
    ratio: Fraction


@dataclass(frozen=True)
class Gap:
    """An overnight move big enough to be worth checking, left as it is."""

    day: date
    change: float  # -0.18 = opened 18% lower


@dataclass(frozen=True)
class Hole:
    """No prices between these two days. A split in between would go unnoticed."""

    after: date
    until: date


@dataclass(frozen=True)
class Adjusted:
    bars: list[Bar]
    adjustments: list[Adjustment]
    gaps: list[Gap]
    holes: list[Hole]


def _match(move: float) -> Fraction | None:
    best = min(RATIOS, key=lambda r: abs(move / float(r) - 1))
    return best if abs(move / float(best) - 1) <= TOLERANCE else None


def adjust(bars: Sequence[Bar]) -> Adjusted:
    """`bars` oldest first. The latest prices are unchanged; earlier ones are scaled."""
    adjustments: list[Adjustment] = []
    gaps: list[Gap] = []
    holes: list[Hole] = []
    for prev, bar in zip(bars, bars[1:], strict=False):
        if (bar.trading_date - prev.trading_date).days > MAX_DAYS_APART:
            holes.append(Hole(prev.trading_date, bar.trading_date))
            continue
        if prev.close <= 0 or bar.open <= 0:
            continue
        move = float(bar.open / prev.close)
        if UNUSUAL_FALL <= move <= UNUSUAL_RISE:
            continue
        ratio = _match(move) if min(prev.close, bar.open) >= MIN_PRICE else None
        if ratio is not None:
            adjustments.append(Adjustment(bar.trading_date, ratio))
        else:
            gaps.append(Gap(bar.trading_date, move - 1))

    out: list[Bar] = []
    factor, pending = Fraction(1), list(adjustments)
    for bar in reversed(bars):  # newest first, picking up each ratio as we pass its day
        while pending and bar.trading_date < pending[-1].day:
            factor *= pending.pop().ratio
        if factor == 1:
            out.append(bar)
            continue
        n, d = factor.numerator, factor.denominator

        def scale(price: Decimal, n: int = n, d: int = d) -> Decimal:
            return (price * n / d).quantize(Decimal("0.0001"))

        out.append(replace(bar, open=scale(bar.open), high=scale(bar.high), low=scale(bar.low),
                           close=scale(bar.close), volume=bar.volume * d // n))
    out.reverse()
    return Adjusted(out, adjustments, gaps, holes)
