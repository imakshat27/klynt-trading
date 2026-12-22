"""A strategy's real orders: suggested in the evening, sent only when the user approves them."""

import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest

from backend.api import suggestion_routes
from backend.api.main import track_live_orders
from backend.core.database import session_scope
from backend.core.models import DailyBar, Order, PriceHistoryDay, Workspace
from backend.execution import approvals
from backend.execution.service import ExecutionService
from backend.strategies import runtime as runs
from backend.strategies.runtime import RunInput
from tests.integration.test_live_mode import fake, live  # noqa: F401

D = Decimal
URL = "/api/v1/suggestions"
# Six weekdays ending Monday 8 January 2024. IDEA drops on the last, so mean reversion wants to buy.
DAYS = [date(2024, 1, d) for d in (1, 2, 3, 4, 5, 8)]


def ist(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2024, 1, day, hour, minute, tzinfo=UTC) - timedelta(hours=5, minutes=30)


def publish(sf, day: date, close=None, status="imported", open_=None):
    with session_scope(sf) as s:
        s.merge(PriceHistoryDay(trading_date=day.isoformat(), status=status, rows=1))
        if close:
            c, o = D(str(close)), D(str(open_ or close))
            s.add(DailyBar(exchange="NSE", symbol="IDEA", trading_date=day.isoformat(), open=o, high=max(o, c) + D("0.1"),
                           low=min(o, c) - D("0.1"), close=c, volume=10_000_000))


class Desk:
    """A run with live suggestions on, and a clock the test can move."""

    def __init__(self, api, fyers, monkeypatch):
        self.api, self.fyers, self.rt = api, fyers, api.app.state.runtime
        self.sf = self.rt.session_factory
        self.now = ist(8, 20)
        for module in (approvals, suggestion_routes, runs):
            monkeypatch.setattr(module, "utcnow", lambda: self.now)
        for day, close in zip(DAYS, (10, 10, 10, 10, 10, 8), strict=True):
            publish(self.sf, day, close)
        with session_scope(self.sf) as s:
            self.ws = s.query(Workspace).one().id
        self.run = self.rt.strategies.start(self.ws, None, RunInput(
            "mean_reversion", {"period": 5, "deviation": 10}, "IDEA", D(1000), D(0)), now=self.now)

    def switch(self, budget):
        return self.api.post(f"/api/v1/strategies/runs/{self.run}/live", json={"budget": budget})

    def list(self):
        return self.api.get(URL).json()

    def only(self):
        [one] = self.list()
        return one

    def preview(self, sid=None):
        return self.api.get(f"{URL}/{sid or self.list()[0]['id']}/preview").json()

    def approve(self, quantity, limit, sid=None):
        return self.api.post(f"{URL}/{sid or self.list()[0]['id']}/approve",
                             json={"quantity": quantity, "limit_price": str(limit)})

    def evening(self, day: int, *a, **kw):
        publish(self.sf, date(2024, 1, day), *a, **kw)
        self.now = ist(day, 20)
        self.rt.strategies.advance_all(self.now)

    def buy(self, quantity=2):
        """Approve the first suggestion on Tuesday morning and let it fill."""
        self.switch("100")
        self.now = ist(9, 10)
        r = self.approve(quantity, "7.98")
        assert r.status_code == 200 and r.json()["status"] == "OPEN", r.text
        [oid] = self.fyers.book
        self.fyers.fill(oid, 7.95)
        track_live_orders(self.rt, ExecutionService(self.rt))


@pytest.fixture
def desk(authed, live, monkeypatch):  # noqa: F811
    return Desk(authed, live, monkeypatch)


def test_nothing_is_suggested_until_it_is_switched_on(desk):
    assert desk.list() == []
    detail = desk.switch("100").json()
    assert D(detail["live_budget"]) == 100 and detail["live_shares"] == 0
    one = desk.only()
    assert (one["symbol"], one["side"], one["state"], one["signal_date"]) == ("IDEA", "BUY", "open", "2024-01-08")
    assert one["note"] == "" and datetime.fromisoformat(one["expires_at"]) == ist(9, 15, 30)
    assert desk.fyers.posts() == []
    desk.switch(None)
    assert desk.only()["state"] == "withdrawn"
    desk.switch("100")
    assert desk.only()["state"] == "open"


def test_what_you_approve_is_exactly_what_is_sent(desk):
    desk.switch("100")
    assert "market is closed" in desk.preview()["blocked"]
    assert desk.approve(1, "7.98").status_code == 409
    desk.now = ist(9, 10)
    p = desk.preview()
    # Best offer 7.95, plus 0.3% rounded up to a tick. The account's 57.85 buys 7.
    assert p["blocked"] is None and p["limit_price"] == "7.98" and p["quantity"] == 7
    assert "57.85 available" in p["warnings"][0] and "already holds 3 IDEA" in p["warnings"][1]
    r = desk.approve(2, p["limit_price"])
    assert r.status_code == 200, r.text
    [post] = desk.fyers.posts()
    sent = json.loads(post.content)
    assert (sent["symbol"], sent["qty"], sent["side"], sent["type"], sent["limitPrice"], sent["productType"]) == (
        "NSE:IDEA-EQ", 2, 1, 1, 7.98, "CNC")
    order = desk.api.get(f"/api/v1/orders/{r.json()['order_id']}").json()["order"]
    assert order["origin"] == "strategy" and order["origin_ref"] == desk.run
    assert desk.only()["state"] == "sent"
    assert "suggestion.approved" in {e["action"] for e in desk.api.get("/api/v1/audit").json()}


def test_one_share_too_expensive(desk):
    desk.switch("100")
    desk.now = ist(9, 10)
    desk.fyers.PRICES = {**desk.fyers.PRICES, "NSE:IDEA-EQ": 60.0}
    assert "more than the funds in your account" in desk.preview()["blocked"]


def test_approving_twice_sends_one_order(desk):
    desk.switch("100")
    desk.now = ist(9, 10)
    assert desk.approve(1, "7.98").status_code == 200
    assert desk.approve(1, "7.98").status_code == 409
    assert len(desk.fyers.posts()) == 1


def test_a_timeout_does_not_allow_a_second_order(desk):
    desk.switch("100")
    desk.now = ist(9, 10)
    desk.fyers.order_timeouts = 1
    desk.approve(1, "7.98")
    desk.now = ist(9, 11)
    assert desk.approve(1, "7.98").status_code == 409
    assert len(desk.fyers.posts()) == 1


def test_a_refused_order_can_be_tried_again(desk):
    desk.switch("100")
    desk.now = ist(9, 10)
    r = desk.approve(12, "7.98").json()  # the account only has 57.85
    assert r["status"] == "REJECTED" and "available funds" in r["rejection_reason"]
    one = desk.only()
    assert one["state"] == "open" and "available funds" in one["problem"]
    assert desk.approve(2, "7.98").json()["status"] == "OPEN"
    assert len(desk.fyers.posts()) == 1


def test_a_refused_order_is_withdrawn_when_paused(desk):
    desk.switch("100")
    desk.now = ist(9, 10)
    desk.approve(12, "7.98")
    desk.api.post(f"/api/v1/strategies/runs/{desk.run}/pause")
    assert desk.only()["state"] == "withdrawn"
    assert desk.approve(1, "7.98").status_code == 409


def test_a_failure_before_sending_reopens_it(desk, monkeypatch):
    desk.switch("100")
    desk.now = ist(9, 10)
    monkeypatch.setattr(ExecutionService, "submit", lambda *a: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        desk.approve(1, "7.98")
    assert desk.only()["state"] == "open"


def test_limits_on_what_can_be_approved(desk):
    desk.switch("100")
    desk.now = ist(9, 10)
    assert "budget" in desk.approve(13, "7.98").json()["detail"]
    assert desk.approve(0, "7.98").status_code == 422
    r = desk.approve(1, "9.50").json()  # far from the market price
    assert r["status"] == "REJECTED" and "from last" in r["rejection_reason"]
    assert desk.fyers.posts() == []


def test_it_expires_at_the_close(desk):
    desk.switch("100")
    desk.now = ist(9, 15, 29)
    assert desk.only()["state"] == "open"
    desk.now = ist(9, 15, 31)
    assert desk.only()["state"] == "expired"
    assert "expired" in desk.approve(1, "7.98").json()["detail"]
    assert desk.fyers.posts() == []


def test_a_holiday_moves_the_expiry(desk):
    desk.switch("100")
    desk.evening(9, status="no_trading")
    one = desk.only()
    assert one["state"] == "open" and datetime.fromisoformat(one["expires_at"]) == ist(10, 15, 30)


def test_missing_prices_mean_no_suggestion(desk):
    publish(desk.sf, date(2024, 1, 9), status="failed")
    publish(desk.sf, date(2024, 1, 10), 8)
    desk.now = ist(9, 9)
    desk.switch("100")
    assert desk.list() == []


def test_dismissed_stays_dismissed(desk):
    desk.switch("100")
    assert desk.api.post(f"{URL}/{desk.only()['id']}/dismiss").status_code == 204
    desk.rt.strategies.advance_all(desk.now)
    assert desk.only()["state"] == "dismissed"
    desk.now = ist(9, 10)
    assert desk.approve(1, "7.98").status_code == 409


def test_a_missed_purchase_is_not_chased(desk):
    desk.switch("100")
    desk.evening(9, 8.1)  # the paper run bought at the open; the user never answered
    assert [x["state"] for x in desk.list()] == ["expired"]


def test_selling_offers_only_what_the_strategy_bought(desk):
    desk.buy(2)
    run = f"/api/v1/strategies/runs/{desk.run}"
    assert desk.api.get(run).json()["live_shares"] == 2
    desk.evening(9, 8.1)
    assert len(desk.list()) == 1
    desk.evening(10, 10)  # back at its average: sell
    assert desk.list()[0]["side"] == "SELL" and desk.list()[0]["state"] == "open"

    desk.evening(11, 10)  # not answered. The paper run sold; the real shares are still there
    assert [x["state"] for x in desk.list()] == ["open", "expired", "sent"]
    desk.now = ist(12, 10)
    p = desk.preview()
    assert p["quantity"] == 2 and p["limit_price"] == "7.82" and p["blocked"] is None  # 1 other share is left alone
    assert "Only 2 shares" in desk.approve(3, "7.82").json()["detail"]
    assert desk.approve(2, "7.82").json()["status"] == "OPEN"
    assert json.loads(desk.fyers.posts()[-1].content)["side"] == -1
    desk.fyers.fill(list(desk.fyers.book)[-1], 7.85)
    desk.rt.live_tracked_at.clear()
    track_live_orders(desk.rt, ExecutionService(desk.rt))
    assert desk.api.get(run).json()["live_shares"] == 0


def test_a_split_changes_the_shares_to_sell(desk):
    desk.buy(2)
    with session_scope(desk.sf) as s:
        s.query(Order).one().created_at = ist(9, 10)
    desk.evening(9, 8)
    desk.evening(10, 4)  # 2 for 1
    assert desk.api.get(f"/api/v1/strategies/runs/{desk.run}").json()["live_shares"] == 4


def test_paper_mode_and_the_emergency_stop_block_it(desk):
    desk.switch("100")
    desk.now = ist(9, 10)
    desk.api.post("/api/v1/brokers/mode", json={"mode": "paper"})
    assert "paper mode" in desk.approve(1, "7.98").json()["detail"]
    desk.api.post("/api/v1/brokers/mode", json={"mode": "live", "confirm": "LIVE"})
    desk.api.post("/api/v1/risk/emergency-stop", json={"engaged": True})
    assert desk.only()["state"] == "withdrawn"
    assert desk.approve(1, "7.98").status_code == 409
    assert desk.fyers.posts() == []


def test_ending_and_deleting_the_strategy(desk):
    desk.switch("100")
    run = f"/api/v1/strategies/runs/{desk.run}"
    desk.api.post(f"{run}/stop")
    assert desk.only()["state"] == "withdrawn"
    desk.evening(9, 8.1)
    desk.evening(10, 8.1)
    assert desk.switch("100").status_code == 422
    assert desk.api.delete(run).status_code == 204
    assert desk.list() == []


def test_another_workspace_cannot_see_or_approve(desk):
    desk.switch("100")
    sid = desk.only()["id"]
    from backend.execution.approvals import Approvals
    from backend.execution.service import OrderError
    with pytest.raises(OrderError, match="not found"):
        Approvals(desk.rt).approve("ws_other", None, sid, quantity=1, limit_price=D("7.98"))
    desk.api.headers.pop("Authorization")
    desk.api.cookies.clear()
    assert desk.api.get(URL).status_code == 401
    assert desk.approve(1, "7.98", sid).status_code == 401
