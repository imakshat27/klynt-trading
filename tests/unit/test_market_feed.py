from datetime import timedelta
from decimal import Decimal as D

import pytest

from backend.market_data.feed import SimulatedFeed


@pytest.fixture
def feed():
    return SimulatedFeed({"INFY": D(1600)}, seed=3, history_minutes=600)


def test_history_ends_at_current_price(feed):
    candles = feed.get_candles("INFY", 60, 100)
    assert len(candles) == 100
    assert candles[-1].close == feed.get_quote("INFY").last == D("1600.00")


def test_past_candles_do_not_change_when_price_ticks(feed):
    before = feed.get_candles("INFY", 300, 40)
    feed.tick()
    feed.tick()
    after = feed.get_candles("INFY", 300, 40)
    assert before[:-1] == after[:-1]
    assert after[-1].close == feed.get_quote("INFY").last


def test_new_minute_opens_a_new_bar(feed):
    last = feed.get_candles("INFY", 60, 1)[0]
    feed.set_price("INFY", D(1650), at=last.start + timedelta(minutes=1, seconds=5))
    newest = feed.get_candles("INFY", 60, 2)
    assert newest[0] == last and newest[1].open == last.close and newest[1].close == D(1650)


def test_aggregation_respects_ohlc(feed):
    for c in feed.get_candles("INFY", 900, 30):
        assert c.low <= min(c.open, c.close) <= max(c.open, c.close) <= c.high
        assert c.start.timestamp() % 900 == 0


def test_rejects_unsupported_interval(feed):
    with pytest.raises(ValueError):
        feed.get_candles("INFY", 120, 10)


def test_quote_carries_previous_days_close():
    from backend.market_data.feed import IST

    feed = SimulatedFeed({"INFY": D(1600)}, seed=3, history_minutes=3 * 24 * 60)
    quote = feed.get_quote("INFY")
    midnight = quote.timestamp.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0)
    before = [c for c in feed.get_candles("INFY", 60, 3 * 24 * 60) if c.start < midnight]
    assert quote.prev_close is not None and quote.prev_close == before[-1].close
