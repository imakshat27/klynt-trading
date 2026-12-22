"""What a strategy is.

A strategy is given one finished daily bar at a time and answers BUY, SELL or HOLD. That is all it
can do: it has no broker, no credentials and no order size. Whoever runs it (the backtester now,
the paper runner next) decides what an answer turns into. The same class therefore works for past
prices and for running day by day.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from typing import ClassVar

from backend.market_data.history import Bar


class Signal(StrEnum):
    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


class ParamError(ValueError):
    """A setting is missing its limits or doesn't fit with another. The message is for the user."""


@dataclass(frozen=True)
class Param:
    key: str
    label: str
    default: float
    min: float
    max: float
    help: str
    unit: str = ""
    whole: bool = True  # whole numbers only

    def clean(self, value: object) -> float:
        try:
            v = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise ParamError(f"{self.label} must be a number") from None
        if not isfinite(v) or not self.min <= v <= self.max:
            raise ParamError(f"{self.label} must be between {self.min:g} and {self.max:g}")
        if self.whole and v != int(v):
            raise ParamError(f"{self.label} must be a whole number")
        return int(v) if self.whole else v


class Strategy(ABC):
    key: ClassVar[str]
    version: ClassVar[int] = 1  # raise when the rules change, so old results stay explainable
    name: ClassVar[str]
    summary: ClassVar[str]  # the rule in one sentence
    idea: ClassVar[str]  # why anyone would try it
    weakness: ClassVar[str]  # when it loses
    params: ClassVar[tuple[Param, ...]]

    def __init__(self, values: Mapping[str, object] | None = None) -> None:
        values = values or {}
        unknown = set(values) - {p.key for p in self.params}
        if unknown:
            raise ParamError(f"Unknown setting: {', '.join(sorted(unknown))}")
        self.p: dict[str, float] = {p.key: p.clean(values.get(p.key, p.default)) for p in self.params}
        self.note = ""  # what the last answer was based on, for the decision log
        self.check()
        self.setup()

    def check(self) -> None:  # noqa: B027 - optional
        """Raise ParamError if settings don't make sense together."""

    @abstractmethod
    def setup(self) -> None:
        """Create the indicators."""

    @abstractmethod
    def warmup(self) -> int:
        """How many earlier bars the indicators need before their first answer means anything."""

    @abstractmethod
    def on_bar(self, bar: Bar, holding: bool) -> Signal:
        """Called once per day, after the close, oldest first.

        `holding` may change the answer but must not change what the strategy remembers: a paper
        run rebuilds its indicators after a restart by replaying the past without it. Set
        `self.note` to the numbers behind the answer."""
