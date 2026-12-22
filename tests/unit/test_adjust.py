"""Splits and bonus issues are smoothed out of the prices; real falls are not."""

from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

from backend.core.database import session_scope
from backend.core.models import DailyBar, PriceHistoryDay
from backend.market_data.adjust import adjust
from backend.market_data.history import Bar

D = Decimal
DAY0 = date(2024, 1, 1)


def bar(i: int, open_, close=None, *, volume=10_000_000) -> Bar:
    o, c = D(str(open_)), D(str(open_ if close is None else close))
    return Bar("X", DAY0 + timedelta(days=i), o, max(o, c), min(o, c), c, volume)


def test_a_split_is_smoothed_out():
    # Nestle's real prices around its 10-for-1 split on 5 January 2024
    bars = [bar(0, 26851.05, 27116.4, volume=1000), bar(1, 2754, 2666.4)]
    a = adjust(bars)
    assert [(x.day, x.ratio) for x in a.adjustments] == [(bars[1].trading_date, Fraction(1, 10))]
    assert a.bars[0].close == D("2711.64") and a.bars[0].volume == 10_000 and a.bars[1] == bars[1]


def test_two_splits_multiply():
    a = adjust([bar(0, 1000), bar(1, 500), bar(2, 100)])  # 1:1 bonus, then a 5-for-1 split
    assert [b.close for b in a.bars] == [D(100), D(100), D(100)]


def test_falls_that_could_be_real_are_reported_not_changed():
    bars = [bar(0, 100), bar(1, 80), bar(2, 78)]
    a = adjust(bars)
    assert a.bars == bars and [round(g.change, 2) for g in a.gaps] == [-0.2]
    # Divi's Lab doubled over nine months missing from the store. That isn't a reverse split.
    far = adjust([bar(0, 6140), bar(271, 12800)])
    assert far.adjustments == [] and far.gaps == [] and far.holes[0].until == DAY0 + timedelta(days=271)
    penny = adjust([bar(0, "0.15"), bar(1, "0.10")])
    assert penny.adjustments == []  # one tick, not a bonus issue


def test_symbol_lookup_and_adjusted_bars(authed, session_factory):
    with session_scope(session_factory) as s:
        for d, sym, px in (("2024-01-04", "NEST", 27000), ("2024-01-05", "NEST", 2700), ("2024-01-05", "FINEST", 10)):
            s.add(DailyBar(exchange="NSE", symbol=sym, trading_date=d, open=D(px), high=D(px), low=D(px), close=D(px),
                           volume=10))
        s.add(PriceHistoryDay(trading_date="2024-01-05", status="imported", rows=2))
    assert authed.get("/api/v1/history/symbols", params={"q": "nes"}).json() == ["NEST", "FINEST"]
    assert authed.get("/api/v1/history/symbols", params={"q": "%"}).json() == []
    raw = authed.get("/api/v1/history/bars", params={"symbol": "NEST"}).json()
    fixed = authed.get("/api/v1/history/bars", params={"symbol": "NEST", "adjusted": True}).json()
    assert D(raw[0]["close"]) == 27000 and D(fixed[0]["close"]) == 2700
