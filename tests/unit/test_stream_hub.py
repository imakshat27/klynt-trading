from backend.streaming.hub import Subscriber


def test_quotes_coalesce_to_the_newest_per_symbol():
    sub = Subscriber("ws-1", symbols={"TCS"})
    for last in ("100", "101", "102"):
        sub.offer_quote({"symbol": "TCS", "last": last})
    sub.offer_quote({"symbol": "INFY", "last": "9"})  # not subscribed
    quotes, events = sub.drain()
    assert quotes == [{"symbol": "TCS", "last": "102"}]
    assert events == []
    assert not sub.wake.is_set()


def test_events_stay_in_order_and_in_their_workspace():
    sub = Subscriber("ws-1")
    sub.offer_event({"workspace_id": "ws-1", "event_type": "order.filled"})
    sub.offer_event({"workspace_id": "ws-2", "event_type": "order.filled"})  # someone else's
    sub.offer_event({"workspace_id": "ws-1", "event_type": "order.cancelled"})
    _, events = sub.drain()
    assert [e["event_type"] for e in events] == ["order.filled", "order.cancelled"]
