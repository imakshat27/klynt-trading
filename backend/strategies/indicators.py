"""Technical indicators that take one price at a time.

Each `update(price)` returns the indicator including that price, or None until it has seen enough
of them. Working one price at a time means an indicator cannot use a future price: it hasn't been
given one. The same objects work for a backtest and for a strategy running day by day.

These are floats, unlike money (always Decimal): they are statistics used to make a decision.
"""

from __future__ import annotations

from collections import deque
from math import sqrt


class Sma:
    """Simple moving average: the plain average of the last n prices."""

    def __init__(self, n: int) -> None:
        self.window: deque[float] = deque(maxlen=n)

    def update(self, price: float) -> float | None:
        self.window.append(price)
        return sum(self.window) / len(self.window) if len(self.window) == self.window.maxlen else None


class Ema:
    """Exponential moving average: recent prices count more. Starts from the SMA of the first n."""

    def __init__(self, n: int) -> None:
        self.alpha = 2 / (n + 1)
        self._seed = Sma(n)
        self.value: float | None = None

    def update(self, price: float) -> float | None:
        if self.value is None:
            self.value = self._seed.update(price)
        else:
            self.value += self.alpha * (price - self.value)
        return self.value


class Rsi:
    """Relative strength index (Wilder): 0-100, how much of the recent movement was upwards."""

    def __init__(self, n: int) -> None:
        self.n = n
        self.prev: float | None = None
        self.seen = 0
        self.gain = self.loss = 0.0

    def update(self, price: float) -> float | None:
        if self.prev is None:
            self.prev = price
            return None
        change, self.prev = price - self.prev, price
        up, down = max(change, 0.0), max(-change, 0.0)
        self.seen += 1
        if self.seen <= self.n:  # the first value is a plain average of n changes
            self.gain += up / self.n
            self.loss += down / self.n
            if self.seen < self.n:
                return None
        else:
            self.gain += (up - self.gain) / self.n
            self.loss += (down - self.loss) / self.n
        total = self.gain + self.loss
        return 50.0 if total == 0 else 100 * self.gain / total


class Bollinger:
    """An n-day average with bands k standard deviations either side: (lower, middle, upper)."""

    def __init__(self, n: int, k: float) -> None:
        self.sma, self.k = Sma(n), k

    def update(self, price: float) -> tuple[float, float, float] | None:
        mid = self.sma.update(price)
        if mid is None:
            return None
        w = self.sma.window
        sd = sqrt(sum((p - mid) ** 2 for p in w) / len(w))
        return mid - self.k * sd, mid, mid + self.k * sd


class Cross:
    """Reports the day one line crosses another: +1 crossed above, -1 crossed below, else 0."""

    def __init__(self) -> None:
        self.side = 0

    def update(self, a: float | None, b: float | None) -> int:
        if a is None or b is None or a == b:
            return 0
        side = 1 if a > b else -1
        crossed = side if self.side and side != self.side else 0
        self.side = side
        return crossed
