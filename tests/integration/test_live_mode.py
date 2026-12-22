"""Live mode with FYERS: switching, real prices and the real portfolio, with orders still off.

Runs against the fake FYERS server from test_fyers.py, extended with market-data answers.
"""

import json
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from backend.api.main import track_live_orders
from backend.brokers.fyers import broker as fyers_broker
from backend.brokers.fyers import client as fyers_client
from backend.brokers.fyers import instruments as fyers_instruments
from backend.brokers.fyers import service as fyers_service
from backend.brokers.fyers.broker import order_tag
from backend.core.domain import OrderOrigin, OrderType, Side
from backend.core.models import BrokerApiUsage, BrokerConnection
from backend.execution.service import ExecutionService, OrderError, OrderInput
from tests.integration.test_fyers import APP_ID, SECRET, FakeFyers, _connect
from tests.integration.test_stream import URL, _cookie, _next


def master_csv() -> str:
    """A small NSE symbol master in FYERS' column layout, padded with made-up stocks."""
    rows = [("SBIN", "STATE BANK OF INDIA", "1", "0.05"), ("IDEA", "VODAFONE IDEA LTD", "1", "0.01"),
            ("TCS", "TATA CONSULTANCY SERV LT", "1", "0.1")]
    rows += [(f"STOCK{i}", f"MADE UP {i} LTD", "1", "0.01") for i in range(120)]
    lines = [f"1012000000{i},{name},0,{lot},{tick},INE0000000{i},0915-1530|1815-1915:,2026-12-21,,NSE:{sym}-EQ,10,10,{i},{sym},"
             for i, (sym, name, lot, tick) in enumerate(rows)]
    lines.append("101200000999,SOME BOND,0,1,0.01,INE999,0915-1530:,2026-12-21,,NSE:SGBX-GB,10,10,999,SGBX,")
    return "\n".join(lines)


class FakeFyersMarket(FakeFyers):
    """Adds /data/quotes and /data/history, in the shapes from FYERS' docs, and the symbol master."""

    PRICES = {"NSE:SBIN-EQ": 592.5, "NSE:IDEA-EQ": 7.9, "NSE:TCS-EQ": 3410.0}

    def __init__(self) -> None:
        super().__init__()
        self.book: dict[str, dict] = {}  # FYERS order id -> order book row
        self.trades: list[dict] = []
        self.order_timeouts = 0  # how many order requests time out *after* FYERS took them
        self.reject_with: str | None = None

    def _orders(self, request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            rows = list(self.book.values())
            if "id" in request.url.params:
                rows = [r for r in rows if r["id"] == request.url.params["id"]]
            return httpx.Response(200, json={"s": "ok", "code": 200, "orderBook": rows})
        body = json.loads(request.content)
        if request.method == "POST":
            if self.reject_with:
                return httpx.Response(400, json={"s": "error", "code": -50, "message": self.reject_with})
            oid = f"2612210000{len(self.book) + 1:04d}"
            self.book[oid] = {"id": oid, "symbol": body["symbol"], "qty": body["qty"], "type": body["type"],
                              "side": body["side"], "productType": body["productType"], "limitPrice": body["limitPrice"],
                              "stopPrice": body["stopPrice"], "status": 6, "filledQty": 0, "tradedPrice": 0,
                              "orderTag": f"1:{body['orderTag']}", "message": "", "body": body}
        elif request.method == "PATCH":
            oid = body["id"]
            self.book[oid].update(qty=body["qty"], limitPrice=body["limitPrice"], stopPrice=body["stopPrice"])
        else:
            oid = body["id"]
            self.book[oid]["status"] = 1
        if self.order_timeouts:
            self.order_timeouts -= 1
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={"s": "ok", "code": 1101, "message": "Order submitted", "id": oid})

    def fill(self, oid: str, price: float) -> None:
        row = self.book[oid]
        row.update(status=2, filledQty=row["qty"], tradedPrice=price)
        self.trades.append({"orderNumber": oid, "tradeNumber": f"T{len(self.trades) + 1}", "tradedQty": row["qty"],
                            "tradePrice": price, "orderDateTime": "21-Dec-2026 10:15:00"})

    def posts(self) -> list[httpx.Request]:
        return [c for c in self.calls if c.url.path.endswith("/orders/sync") and c.method == "POST"]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/orders/sync") or path.endswith("/api/v3/orders") or path.endswith("/tradebook"):
            self.calls.append(request)
            if request.headers.get("authorization") != f"{APP_ID}:tok-1" or not self.token_valid:
                return httpx.Response(401, json={"s": "error", "code": -16, "message": "Could not authenticate"})
            if path.endswith("/tradebook"):
                return httpx.Response(200, json={"s": "ok", "code": 200, "tradeBook": self.trades})
            return self._orders(request)
        if request.url.host == "public.fyers.in":
            return httpx.Response(200, text=master_csv())
        if path.startswith("/data/"):
            self.calls.append(request)
            if request.headers.get("authorization") != f"{APP_ID}:tok-1" or not self.token_valid:
                return httpx.Response(401, json={"s": "error", "code": -16, "message": "Could not authenticate"})
            if path == "/data/quotes":
                names = request.url.params["symbols"].split(",")
                return httpx.Response(200, json={"code": 200, "d": [
                    {"n": n, "s": "ok", "v": {"lp": self.PRICES[n], "bid": self.PRICES[n] - 0.05,
                                              "ask": self.PRICES[n] + 0.05, "prev_close_price": 580.0, "symbol": n}}
                    for n in names if n in self.PRICES]})
            if path == "/data/history":
                return httpx.Response(200, json={"s": "ok", "candles": [
                    [1766300400, 590, 593, 589, 592, 1000], [1766301300, 592, 594, 591, 593.5, 1200]]})
        return super().__call__(request)

    def data_calls(self) -> list[httpx.Request]:
        return [c for c in self.calls if c.url.path.startswith("/data/")]


@pytest.fixture
def fake(authed):
    fake = FakeFyersMarket()
    authed.app.state.runtime.http = httpx.Client(transport=httpx.MockTransport(fake))
    fyers_service._ACCOUNTS.clear()
    fyers_client.ACCOUNT_LIMITER._calls.clear()
    fyers_client.DATA_LIMITER._calls.clear()
    fyers_instruments._symbols.clear()
    return fake


def _go_live(authed):
    return authed.post("/api/v1/brokers/mode", json={"mode": "live", "confirm": "LIVE"})


def test_going_live_needs_a_login_and_typed_confirmation(authed, fake):
    assert _go_live(authed).status_code == 409  # FYERS not connected yet
    authed.put("/api/v1/brokers/fyers", json={"app_id": APP_ID, "secret": SECRET})
    assert _go_live(authed).status_code == 409  # keys saved, but not logged in
    _connect(authed)
    assert authed.post("/api/v1/brokers/mode", json={"mode": "live"}).status_code == 422
    assert authed.post("/api/v1/brokers/mode", json={"mode": "live", "confirm": "yes"}).status_code == 422
    r = _go_live(authed)
    assert r.status_code == 200 and r.json()["mode"] == "live"
    assert authed.get("/api/v1/system/health").json()["broker"]["broker"] == "fyers"
    # Going back to paper needs nothing.
    assert authed.post("/api/v1/brokers/mode", json={"mode": "paper"}).json()["mode"] == "paper"
    assert authed.get("/api/v1/system/health").json()["broker"]["broker"] == "paper"


def test_paper_mode_never_uses_fyers_prices(authed, fake):
    """FYERS' terms forbid its data in paper trading."""
    _connect(authed)
    quotes = authed.get("/api/v1/market/quotes", params={"symbols": "TCS"}).json()
    assert quotes[0]["simulated"] is True
    authed.get("/api/v1/market/candles", params={"symbol": "TCS", "interval": 900})
    assert fake.data_calls() == []


def test_live_mode_shows_fyers_prices_and_charts(authed, fake):
    _connect(authed)
    _go_live(authed)
    quotes = authed.get("/api/v1/market/quotes", params={"symbols": "SBIN,TCS"}).json()
    assert {q["symbol"]: (q["last"], q["simulated"]) for q in quotes} == {
        "SBIN": ("592.5", False), "TCS": ("3410", False)}
    assert quotes[0]["prev_close"] == "580"
    one = authed.get("/api/v1/market/quotes/SBIN").json()
    assert one["last"] == "592.5"
    assert len(fake.data_calls()) == 1  # both answers came from one request, then the cache

    candles = authed.get("/api/v1/market/candles", params={"symbol": "SBIN", "interval": 900}).json()
    assert [c["close"] for c in candles] == ["592", "593.5"]
    authed.get("/api/v1/market/candles", params={"symbol": "SBIN", "interval": 900})
    assert len(fake.data_calls()) == 2  # the second chart load is cached

    feed = authed.get("/api/v1/system/health").json()["market_feed"]
    assert feed["simulated"] is False and feed["source"] == "fyers" and feed["requests_used_today"] == 2


def test_live_search_finds_every_nse_stock(authed, fake):
    def search(q):
        return [i["symbol"] for i in authed.get("/api/v1/instruments", params={"q": q}).json()]

    _connect(authed)  # logging in loads FYERS' stock list in the background
    assert search("STOCK42") == []  # paper mode can only price its simulated stocks
    _go_live(authed)
    assert search("STOCK42") == ["STOCK42"]
    assert search("SGBX") == []  # bonds and other series are left out
    with authed.app.state.runtime.session_factory() as s:
        from backend.core.models import Instrument

        sbin = s.scalars(select(Instrument).where(Instrument.symbol == "SBIN")).one()
        assert sbin.tick_size == Decimal("0.05")


def test_search_ranks_the_best_match_first(authed, fake):
    _connect(authed)
    _go_live(authed)

    def search(q):
        return [i["symbol"] for i in authed.get("/api/v1/instruments", params={"q": q, "limit": 5}).json()]

    # STOCK1 is an exact symbol; STOCK10..STOCK19 start with it; nothing found would come after
    assert search("stock1")[:2] == ["STOCK1", "STOCK10"]
    assert search("TCS")[0] == "TCS"
    assert search("state bank") == ["SBIN"]  # by name
    found = authed.get("/api/v1/instruments", params={"symbols": "TCS,STOCK99,NOPE"}).json()
    assert sorted(i["symbol"] for i in found) == ["STOCK99", "TCS"]


def test_requests_are_counted_in_the_database(authed, fake):
    _connect(authed)
    _go_live(authed)
    authed.get("/api/v1/market/quotes", params={"symbols": "SBIN"})
    with authed.app.state.runtime.session_factory() as s:
        assert s.scalars(select(BrokerApiUsage.used)).one() == 1


def _buy(authed, **extra):
    body = {"symbol": "IDEA", "side": "BUY", "order_type": "LIMIT", "quantity": "1", "limit_price": "7.9", **extra}
    return authed.post("/api/v1/orders", json=body)


@pytest.fixture
def live(authed, fake, monkeypatch):
    monkeypatch.setattr(fyers_broker, "is_market_open", lambda now: True)
    _connect(authed)
    _go_live(authed)
    return fake


def test_a_live_order_goes_to_fyers(authed, live):
    r = _buy(authed)
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["status"] == "OPEN" and order["mode"] == "live" and order["product"] == "CNC"
    [post] = live.posts()
    sent = json.loads(post.content)
    assert sent | {"orderTag": None} == {
        "symbol": "NSE:IDEA-EQ", "qty": 1, "type": 1, "side": 1, "productType": "CNC", "limitPrice": 7.9,
        "stopPrice": 0.0, "validity": "DAY", "disclosedQty": 0, "offlineOrder": False, "stopLoss": 0,
        "takeProfit": 0, "orderTag": None}
    assert sent["orderTag"] == order_tag(order["client_order_id"])
    assert order["broker_order_id"] in live.book


def test_intraday_orders(authed, live):
    assert _buy(authed, product="INTRADAY").status_code == 201
    assert json.loads(live.posts()[0].content)["productType"] == "INTRADAY"


def test_no_orders_outside_market_hours(authed, live, monkeypatch):
    """FYERS' API refuses after-market orders, so Klynt doesn't send them."""
    monkeypatch.setattr(fyers_broker, "is_market_open", lambda now: False)
    order = _buy(authed).json()
    assert order["status"] == "REJECTED" and "market is closed" in order["rejection_reason"]
    assert live.posts() == []


def test_fills_are_tracked(authed, live):
    order = _buy(authed).json()
    live.fill(order["broker_order_id"], 7.89)
    runtime = authed.app.state.runtime
    track_live_orders(runtime, ExecutionService(runtime))
    detail = authed.get(f"/api/v1/orders/{order['id']}").json()
    assert detail["order"]["status"] == "FILLED" and detail["order"]["average_price"] == "7.89"
    assert [(e["quantity"], e["price"]) for e in detail["executions"]] == [("1", "7.89")]


def test_tracking_waits_between_checks(authed, live):
    _buy(authed)
    runtime = authed.app.state.runtime
    service = ExecutionService(runtime)
    reads = lambda: len([c for c in live.calls if c.url.path.endswith("/api/v3/orders")])  # noqa: E731
    track_live_orders(runtime, service, now=1000.0)
    first = reads()
    track_live_orders(runtime, service, now=1002.0)
    assert reads() == first  # too soon
    track_live_orders(runtime, service, now=1006.0)
    assert reads() == first + 1


def test_a_timeout_is_looked_up_never_resent(authed, live):
    live.order_timeouts = 1  # FYERS takes the order, but the answer never arrives
    order = _buy(authed).json()
    assert order["status"] == "OPEN"  # found in the order book by its tag
    assert len(live.posts()) == 1


def test_fyers_rejection_is_shown(authed, live):
    live.reject_with = "Insufficient funds"
    order = _buy(authed).json()
    assert order["status"] == "REJECTED" and "Insufficient funds" in order["rejection_reason"]


def test_cancel_and_modify_a_live_order(authed, live):
    order = _buy(authed).json()
    r = authed.patch(f"/api/v1/orders/{order['id']}", json={"limit_price": "7.95"})
    assert r.status_code == 200, r.text
    assert live.book[order["broker_order_id"]]["limitPrice"] == 7.95
    r = authed.post(f"/api/v1/orders/{order['id']}/cancel")
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"


def test_unapproved_automated_orders_cannot_go_live(authed, live):
    runtime = authed.app.state.runtime
    me = authed.get("/api/v1/auth/me").json()
    with pytest.raises(OrderError) as refused:
        ExecutionService(runtime).submit(me["workspace_id"], None, OrderInput(
            symbol="IDEA", side=Side.BUY, order_type=OrderType.MARKET, quantity=Decimal("1"),
            origin=OrderOrigin.STRATEGY, origin_ref="strat_1"))
    assert refused.value.status_code == 403
    assert live.posts() == []


def test_live_portfolio_is_the_fyers_account(authed, fake):
    _connect(authed)
    _go_live(authed)
    pf = authed.get("/api/v1/portfolio").json()
    assert pf["cash"] == "58.15" and pf["available_funds"] == "57.85"
    held = {p["symbol"]: (p["quantity"], p["last_price"]) for p in pf["positions"]}
    assert held == {"IDEA": ("3", "7.9"), "SBIN": ("2", "592.5")}


def test_removing_fyers_while_live_falls_back_to_paper(authed, fake):
    _connect(authed)
    _go_live(authed)
    assert authed.delete("/api/v1/brokers/fyers").status_code == 204
    assert authed.get("/api/v1/system/health").json()["broker"]["broker"] == "paper"
    with authed.app.state.runtime.session_factory() as s:
        assert s.scalars(select(BrokerConnection.broker).where(BrokerConnection.is_default)).all() == ["paper"]


def test_an_expired_login_says_so_instead_of_failing(authed, fake):
    _connect(authed)
    _go_live(authed)
    fake.token_valid = False
    fyers_service._ACCOUNTS.clear()
    r = authed.get("/api/v1/portfolio")
    assert r.status_code == 503 and "FYERS" in r.json()["detail"]


def test_stream_sends_fyers_prices_in_live_mode(authed, fake):
    _connect(authed)
    _go_live(authed)
    with authed.websocket_connect(URL, headers=_cookie(authed)) as ws:
        assert ws.receive_json() == {"type": "hello"}
        ws.send_json({"op": "subscribe", "symbols": ["SBIN"]})
        snapshot = _next(ws, "quotes")
        assert snapshot["quotes"][0]["symbol"] == "SBIN"
        assert snapshot["quotes"][0]["simulated"] is False
