"""The FYERS connection end to end, against a fake FYERS server (httpx.MockTransport).

No test talks to the real FYERS: the fake answers with the response shapes from the API docs.
"""

import json
import threading
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select

from backend.brokers.fyers import client as fyers_client
from backend.brokers.fyers import service as fyers_service
from backend.brokers.fyers.client import app_id_hash
from backend.core.models import BrokerConnection

APP_ID = "ABC123XYZ-200"
SECRET = "s3cr3t-value"


class FakeFyers:
    def __init__(self) -> None:
        self.calls: list[httpx.Request] = []
        self.token_valid = True
        self.holdings_timeouts = 0  # how many /holdings calls time out before one succeeds
        self.funds_gate: threading.Event | None = None  # when set up, /funds waits for it

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(request)
        path = request.url.path
        if path.endswith("/validate-authcode"):
            body = json.loads(request.content)
            if body != {"grant_type": "authorization_code", "appIdHash": app_id_hash(APP_ID, SECRET), "code": "good-code"}:
                return httpx.Response(400, json={"s": "error", "code": -413, "message": "invalid auth code"})
            return httpx.Response(200, json={"s": "ok", "code": 200, "message": "", "access_token": "tok-1"})
        if request.headers.get("authorization") != f"{APP_ID}:tok-1" or not self.token_valid:
            return httpx.Response(401, json={"s": "error", "code": -16, "message": "Could not authenticate the user"})
        if path.endswith("/profile"):
            return httpx.Response(200, json={"s": "ok", "code": 200, "message": "",
                                             "data": {"name": "TEST USER", "PAN": "FYxxxxxx0S"}})
        if path.endswith("/funds") and self.funds_gate is not None:
            self.funds_gate.wait(5)
        if path.endswith("/funds"):
            return httpx.Response(200, json={"s": "ok", "code": 200, "message": "", "fund_limit": [
                {"id": 1, "title": "Total Balance", "equityAmount": 58.15, "commodityAmount": 0},
                {"id": 2, "title": "Utilized Amount", "equityAmount": 0.3, "commodityAmount": 0},
                {"id": 4, "title": "Realized Profit and Loss", "equityAmount": -0.3, "commodityAmount": 0},
                {"id": 10, "title": "Available Balance", "equityAmount": 57.85, "commodityAmount": 0},
            ]})
        if path.endswith("/holdings") and self.holdings_timeouts:
            self.holdings_timeouts -= 1
            raise httpx.ReadTimeout("slow", request=request)
        if path.endswith("/holdings"):
            return httpx.Response(200, json={"s": "ok", "code": 200, "message": "",
                                             "overall": {"count_total": 1, "pnl_perc": 21.9, "total_current_value": 23.7,
                                                         "total_investment": 19.44, "total_pl": 4.26},
                                             "holdings": [{"symbol": "NSE:IDEA-EQ", "quantity": 3, "remainingQuantity": 3,
                                                           "costPrice": 6.48, "ltp": 7.9, "marketVal": 23.7, "pl": 4.26}]})
        if path.endswith("/positions"):
            return httpx.Response(200, json={"s": "ok", "code": 200, "message": "",
                                             "netPositions": [{"symbol": "NSE:SBIN-EQ", "netQty": 2, "netAvg": 590.5,
                                                               "productType": "INTRADAY", "ltp": 592, "pl": 3,
                                                               "realized_profit": 0, "unrealized_profit": 3}],
                                             "overall": {"pl_total": 3}})
        if path.endswith("/logout"):
            return httpx.Response(200, json={"s": "ok", "code": 200, "message": "logged out"})
        return httpx.Response(404, json={"s": "error", "code": -1, "message": "not found"})


@pytest.fixture
def fake(authed):
    fake = FakeFyers()
    authed.app.state.runtime.http = httpx.Client(transport=httpx.MockTransport(fake))
    fyers_service._ACCOUNTS.clear()
    fyers_client.ACCOUNT_LIMITER._calls.clear()
    return fake


def _connect(authed) -> None:
    assert authed.put("/api/v1/brokers/fyers", json={"app_id": APP_ID.lower(), "secret": SECRET}).status_code == 200
    url = authed.post("/api/v1/brokers/fyers/login").json()["url"]
    state = parse_qs(urlparse(url).query)["state"][0]
    r = authed.get("/api/v1/brokers/fyers/callback", params={"s": "ok", "auth_code": "good-code", "state": state},
                   follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/brokers?fyers=connected"


def test_brokers_need_sign_in(client):
    assert client.get("/api/v1/brokers").status_code == 401
    assert client.put("/api/v1/brokers/fyers", json={"app_id": APP_ID, "secret": SECRET}).status_code == 401


def test_status_never_reveals_the_secret(authed, fake):
    r = authed.put("/api/v1/brokers/fyers", json={"app_id": APP_ID, "secret": SECRET})
    assert r.status_code == 200
    assert r.json()["status"] == "needs_login" and r.json()["app_id"] == APP_ID
    listing = authed.get("/api/v1/brokers").text
    assert SECRET not in listing and "secret" not in listing.lower()
    assert json.loads(listing)["fyers"]["redirect_uri"] == "http://testserver/api/v1/brokers/fyers/callback"
    # and it is not stored in the clear either
    with authed.app.state.runtime.session_factory() as s:
        conn = s.scalars(select(BrokerConnection).where(BrokerConnection.broker == "fyers")).one()
        assert SECRET.encode() not in conn.encrypted_credentials
        assert conn.is_default is False


def test_rejects_a_malformed_app_id(authed, fake):
    r = authed.put("/api/v1/brokers/fyers", json={"app_id": "not an id", "secret": SECRET})
    assert r.status_code == 422


def test_login_flow_and_account_view(authed, fake):
    _connect(authed)
    status = authed.get("/api/v1/brokers").json()["fyers"]
    assert status["status"] == "connected" and status["connected_as"] == "TEST USER"
    assert status["token_expires_at"]

    acct = authed.get("/api/v1/brokers/fyers/account").json()
    assert acct["funds"]["available"] == "57.85"
    assert acct["holdings"][0]["symbol"] == "IDEA" and acct["holdings"][0]["quantity"] == "3"
    assert acct["positions"][0]["symbol"] == "SBIN" and acct["positions"][0]["product"] == "INTRADAY"

    # A second look within a few seconds is served from the cache: no new FYERS calls.
    before = len(fake.calls)
    authed.get("/api/v1/brokers/fyers/account")
    assert len(fake.calls) == before


def test_login_link_is_single_use(authed, fake):
    authed.put("/api/v1/brokers/fyers", json={"app_id": APP_ID, "secret": SECRET})
    state = parse_qs(urlparse(authed.post("/api/v1/brokers/fyers/login").json()["url"]).query)["state"][0]
    first = authed.get("/api/v1/brokers/fyers/callback", params={"auth_code": "bad-code", "state": state},
                       follow_redirects=False)
    assert "fyers=error" in first.headers["location"]
    replay = authed.get("/api/v1/brokers/fyers/callback", params={"auth_code": "good-code", "state": state},
                        follow_redirects=False)
    assert "fyers=error" in replay.headers["location"]
    assert authed.get("/api/v1/brokers").json()["fyers"]["status"] == "needs_login"


def test_forged_state_is_refused(authed, fake):
    authed.put("/api/v1/brokers/fyers", json={"app_id": APP_ID, "secret": SECRET})
    authed.post("/api/v1/brokers/fyers/login")
    r = authed.get("/api/v1/brokers/fyers/callback", params={"auth_code": "good-code", "state": "guessed"},
                   follow_redirects=False)
    assert "fyers=error" in r.headers["location"]
    assert not any(c.url.path.endswith("/validate-authcode") for c in fake.calls)


def test_expired_token_asks_for_a_fresh_login(authed, fake):
    _connect(authed)
    fake.token_valid = False
    r = authed.get("/api/v1/brokers/fyers/account")
    assert r.status_code == 409 and "expired" in r.json()["detail"]
    assert authed.get("/api/v1/brokers").json()["fyers"]["status"] == "expired"


def test_logout_and_remove(authed, fake):
    _connect(authed)
    assert authed.post("/api/v1/brokers/fyers/logout").status_code == 204
    assert any(c.url.path.endswith("/logout") for c in fake.calls)
    assert authed.get("/api/v1/brokers").json()["fyers"]["status"] == "needs_login"
    assert authed.get("/api/v1/brokers/fyers/account").status_code == 409
    assert authed.delete("/api/v1/brokers/fyers").status_code == 204
    assert authed.get("/api/v1/brokers").json()["fyers"]["status"] == "not_configured"


def test_fyers_connection_never_takes_orders(authed, fake):
    _connect(authed)
    r = authed.post("/api/v1/orders", json={"symbol": "INFY", "side": "BUY", "order_type": "MARKET", "quantity": "1"})
    assert r.status_code == 201
    assert authed.get("/api/v1/portfolio").json()["mode"] == "paper"
    assert not any("/orders" in c.url.path for c in fake.calls)


def test_account_calls_send_the_sdk_headers(authed, fake):
    _connect(authed)
    authed.get("/api/v1/brokers/fyers/account")
    funds = next(c for c in fake.calls if c.url.path.endswith("/funds"))
    assert funds.headers["version"] == "3" and funds.headers["content-type"] == "application/json"


def test_a_timeout_is_retried_once(authed, fake):
    _connect(authed)
    fake.holdings_timeouts = 1
    acct = authed.get("/api/v1/brokers/fyers/account").json()
    assert acct["unavailable"] == {} and acct["holdings"][0]["symbol"] == "IDEA"


def test_one_failing_part_does_not_hide_the_rest(authed, fake):
    _connect(authed)
    fake.holdings_timeouts = 5
    r = authed.get("/api/v1/brokers/fyers/account")
    assert r.status_code == 200
    acct = r.json()
    assert "holdings" in acct["unavailable"] and "in time" in acct["unavailable"]["holdings"]
    assert acct["funds"]["available"] == "57.85" and acct["positions"][0]["symbol"] == "SBIN"
    assert acct["holdings"] == []


def test_slow_funds_do_not_hold_up_the_rest(authed, fake, monkeypatch):
    monkeypatch.setattr(fyers_service, "FIRST_LOAD_WAIT_SECONDS", 0.5)
    _connect(authed)
    fake.funds_gate = threading.Event()
    first = authed.get("/api/v1/brokers/fyers/account").json()
    assert first["funds"] is None and "taking a while" in first["unavailable"]["funds"]
    assert first["positions"][0]["symbol"] == "SBIN"

    fake.funds_gate.set()  # FYERS finally answers
    for _ in range(50):
        later = authed.get("/api/v1/brokers/fyers/account").json()
        if later["funds"]:
            break
        time.sleep(0.05)
    assert later["funds"]["available"] == "57.85" and later["unavailable"] == {}
