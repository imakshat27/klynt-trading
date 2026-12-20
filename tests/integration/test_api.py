def test_endpoints_require_auth(client):
    assert client.get("/api/v1/portfolio").status_code == 401
    assert client.post("/api/v1/orders", json={}).status_code in (401, 422)


def test_setup_runs_once(authed):
    assert authed.get("/api/v1/setup/status").json() == {"needs_setup": False}
    again = authed.post("/api/v1/setup", json={"email": "x@example.com", "password": "another-long-pass"})
    assert again.status_code == 409


def test_login_logout(authed):
    authed.headers.pop("Authorization")
    assert authed.post("/api/v1/auth/login", json={"email": "admin@example.com", "password": "wrong-password"}).status_code == 401
    r = authed.post("/api/v1/auth/login", json={"email": "ADMIN@example.com", "password": "correct-horse-battery"})
    assert r.status_code == 200
    authed.headers["Authorization"] = f"Bearer {r.json()['token']}"
    assert authed.get("/api/v1/auth/me").json()["email"] == "admin@example.com"
    assert authed.post("/api/v1/auth/logout").status_code == 204
    assert authed.get("/api/v1/auth/me").status_code == 401


def test_trade_round_trip(authed):
    assert any(i["symbol"] == "INFY" for i in authed.get("/api/v1/instruments", params={"q": "info"}).json())
    r = authed.post("/api/v1/orders", json={"symbol": "infy", "side": "BUY", "order_type": "MARKET", "quantity": "5"})
    assert r.status_code == 201, r.text
    order = r.json()
    assert order["status"] == "FILLED" and order["quantity"] == "5" and order["origin"] == "manual"

    pf = authed.get("/api/v1/portfolio").json()
    assert pf["mode"] == "paper"
    assert [p["symbol"] for p in pf["positions"]] == ["INFY"]
    assert float(pf["cash"]) < 500000

    detail = authed.get(f"/api/v1/orders/{order['id']}").json()
    assert len(detail["executions"]) == 1

    closed = authed.post("/api/v1/positions/INFY/close")
    assert closed.status_code == 201 and closed.json()["side"] == "SELL"
    assert authed.get("/api/v1/positions").json() == []


def test_risk_rejection_and_policy_update(authed):
    authed.patch("/api/v1/risk", json={"max_order_quantity": "2"})
    r = authed.post("/api/v1/orders", json={"symbol": "TCS", "side": "BUY", "order_type": "MARKET", "quantity": "3"})
    assert r.json()["status"] == "REJECTED"
    assert authed.get("/api/v1/risk/violations").json()[0]["rule"] == "max_order_quantity"
    actions = [e["action"] for e in authed.get("/api/v1/audit").json()]
    assert "risk.policy_updated" in actions and "order.risk_rejected" in actions
    assert authed.get("/api/v1/audit/verify").json()["intact"] is True


def test_rejects_bad_input(authed):
    bad = authed.post("/api/v1/orders", json={"symbol": "TCS", "side": "BUY", "order_type": "MARKET", "quantity": "-1"})
    assert bad.status_code == 422
    assert authed.post("/api/v1/orders", json={"symbol": "NOPE", "side": "BUY", "order_type": "MARKET",
                                               "quantity": "1"}).status_code == 404


def test_cancel_limit_and_emergency_stop(authed):
    q = authed.get("/api/v1/market/quotes/ITC").json()
    limit = str(round(float(q["last"]) * 0.97 / 0.05) * 0.05)
    limit = f"{float(limit):.2f}"
    o = authed.post("/api/v1/orders", json={"symbol": "ITC", "side": "BUY", "order_type": "LIMIT", "quantity": "1",
                                            "limit_price": limit}).json()
    assert o["status"] == "OPEN", o
    assert authed.post(f"/api/v1/orders/{o['id']}/cancel").json()["status"] == "CANCELLED"
    assert authed.post("/api/v1/risk/emergency-stop", json={"engaged": True}).json()["engaged"] is True
    assert authed.get("/api/v1/system/health").json()["risk_engine"]["emergency_stop"] is True


def test_modify_resting_order_updates_its_terms(authed):
    q = authed.get("/api/v1/market/quotes/ITC").json()
    limit = f"{round(float(q['last']) * 0.97 / 0.05) * 0.05:.2f}"
    o = authed.post("/api/v1/orders", json={"symbol": "ITC", "side": "BUY", "order_type": "LIMIT", "quantity": "4",
                                            "limit_price": limit}).json()
    assert o["status"] == "OPEN", o
    lower = f"{float(limit) - 0.5:.2f}"
    modified = authed.patch(f"/api/v1/orders/{o['id']}", json={"quantity": "2", "limit_price": lower})
    assert modified.status_code == 200, modified.text
    body = modified.json()
    assert body["status"] == "OPEN" and body["quantity"] == "2" and float(body["limit_price"]) == float(lower)
    assert authed.get(f"/api/v1/orders/{o['id']}").json()["order"]["quantity"] == "2"


def test_candles(authed):
    candles = authed.get("/api/v1/market/candles", params={"symbol": "RELIANCE", "interval": 300, "limit": 50}).json()
    assert len(candles) == 50
    assert all(float(c["low"]) <= float(c["close"]) <= float(c["high"]) for c in candles)


def test_batch_quotes_and_candle_intervals(authed):
    quotes = authed.get("/api/v1/market/quotes", params={"symbols": "infy, TCS,NOPE,INFY"}).json()
    assert [q["symbol"] for q in quotes] == ["INFY", "TCS"]
    assert authed.get("/api/v1/market/candles", params={"symbol": "INFY", "interval": 120}).status_code == 422
    hourly = authed.get("/api/v1/market/candles", params={"symbol": "INFY", "interval": 3600, "limit": 24}).json()
    assert len(hourly) == 24
