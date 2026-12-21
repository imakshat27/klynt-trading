"""Live mode with FYERS: switching, real prices and the real portfolio, with orders still off.

Runs against the fake FYERS server from test_fyers.py, extended with market-data answers.
"""

from decimal import Decimal

import httpx
import pytest
from sqlalchemy import select

from backend.brokers.fyers import client as fyers_client
from backend.brokers.fyers import instruments as fyers_instruments
from backend.brokers.fyers import service as fyers_service
from backend.core.models import BrokerApiUsage, BrokerConnection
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

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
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


def test_requests_are_counted_in_the_database(authed, fake):
    _connect(authed)
    _go_live(authed)
    authed.get("/api/v1/market/quotes", params={"symbols": "SBIN"})
    with authed.app.state.runtime.session_factory() as s:
        assert s.scalars(select(BrokerApiUsage.used)).one() == 1


def test_live_mode_refuses_orders(authed, fake):
    _connect(authed)
    _go_live(authed)
    r = authed.post("/api/v1/orders", json={"symbol": "TCS", "side": "BUY", "order_type": "MARKET", "quantity": "1"})
    assert r.status_code == 409 and "switched on" in r.json()["detail"]
    assert not [c for c in fake.calls if "/orders" in c.url.path]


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
