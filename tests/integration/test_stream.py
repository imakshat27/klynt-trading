"""The /api/v1/stream WebSocket: auth, origin checks, quotes and workspace events."""

import pytest
from starlette.websockets import WebSocketDisconnect

from backend.api.main import market_cycle

URL = "/api/v1/stream"


def _cookie(authed) -> dict[str, str]:
    token = authed.headers["Authorization"].removeprefix("Bearer ")
    return {"cookie": f"klynt_session={token}"}


def _next(ws, kind: str, limit: int = 20) -> dict:
    """Read frames until one of the given type arrives."""
    for _ in range(limit):
        msg = ws.receive_json()
        if msg["type"] == kind:
            return msg
    raise AssertionError(f"no {kind!r} frame")


def test_stream_requires_sign_in(client):
    with client.websocket_connect(URL) as ws, pytest.raises(WebSocketDisconnect) as closed:
        ws.receive_json()
    assert closed.value.code == 4401


def test_stream_refuses_other_sites(authed):
    headers = {**_cookie(authed), "origin": "https://evil.example"}
    with pytest.raises(WebSocketDisconnect) as refused, authed.websocket_connect(URL, headers=headers) as ws:
        ws.receive_json()
    assert refused.value.code == 1008


def test_stream_allows_same_host_origin(authed):
    headers = {**_cookie(authed), "origin": "http://testserver"}
    with authed.websocket_connect(URL, headers=headers) as ws:
        assert ws.receive_json() == {"type": "hello"}


def test_stream_allows_the_page_host_behind_a_proxy(authed):
    headers = {**_cookie(authed), "origin": "https://klynt.example", "x-forwarded-host": "klynt.example"}
    with authed.websocket_connect(URL, headers=headers) as ws:
        assert ws.receive_json() == {"type": "hello"}


def test_subscribe_sends_snapshot_then_ticks(authed, runtime):
    with authed.websocket_connect(URL, headers=_cookie(authed)) as ws:
        assert ws.receive_json() == {"type": "hello"}
        ws.send_json({"op": "subscribe", "symbols": ["tcs", "NOT-A-STOCK"]})
        snapshot = _next(ws, "quotes")
        assert [q["symbol"] for q in snapshot["quotes"]] == ["TCS"]
        assert snapshot["quotes"][0]["prev_close"] is not None

        market_cycle(runtime)  # one market tick, as the background loop would do
        tick = _next(ws, "quotes")
        assert {q["symbol"] for q in tick["quotes"]} == {"TCS"}  # only what was asked for


def test_fills_are_pushed_as_events(authed, runtime):
    with authed.websocket_connect(URL, headers=_cookie(authed)) as ws:
        ws.receive_json()
        r = authed.post("/api/v1/orders", json={"symbol": "INFY", "side": "BUY", "order_type": "MARKET", "quantity": "1"})
        assert r.json()["status"] == "FILLED"
        market_cycle(runtime)  # relays committed outbox events
        events = _next(ws, "events")["events"]
        assert "order.filled" in [e["event_type"] for e in events]


def test_malformed_message_closes(authed):
    with authed.websocket_connect(URL, headers=_cookie(authed)) as ws:
        ws.receive_json()
        ws.send_text("not json")
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.receive_json()
    assert closed.value.code == 4400
