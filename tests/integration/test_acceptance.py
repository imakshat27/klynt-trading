"""PRD 27.2 critical acceptance scenarios that apply to the Phase 0 order path."""

from datetime import timedelta
from decimal import Decimal as D

from sqlalchemy import func, select, update

from backend.brokers.base.adapter import OrderRequest
from backend.core.database import session_scope, utcnow
from backend.core.domain import OrderOrigin, OrderStatus, OrderType, Side
from backend.core.models import Execution, Order, RiskViolation
from backend.execution.service import OrderInput


def buy(symbol="INFY", qty=D(10), **kw):
    return OrderInput(symbol=symbol, side=Side.BUY, order_type=OrderType.MARKET, quantity=qty, **kw)


def count(sf, model, **filters):
    with session_scope(sf) as s:
        return s.scalar(select(func.count()).select_from(model).filter_by(**filters))


def test_timeout_after_accept_does_not_duplicate(service, broker, workspace, session_factory):
    broker.inject_faults.add("timeout_after_accept")
    order = service.submit(workspace["workspace_id"], "u", buy(client_order_id="retry-key-1"))
    assert order.status == OrderStatus.FILLED  # discovered via lookup, not resubmitted
    again = service.submit(workspace["workspace_id"], "u", buy(client_order_id="retry-key-1"))  # client retry
    assert again.id == order.id
    assert len(broker.get_orders()) == 1
    assert count(session_factory, Execution) == 1


def test_timeout_before_accept_becomes_unknown_then_resolved(service, broker, workspace, session_factory):
    broker.inject_faults.add("timeout_before_accept")
    order = service.submit(workspace["workspace_id"], "u", buy())
    assert order.status == OrderStatus.UNKNOWN
    assert broker.get_orders() == []  # nothing was resent automatically
    with session_scope(session_factory) as s:  # age past the grace period
        s.execute(update(Order).values(updated_at=utcnow() - timedelta(minutes=5)))
    service.reconcile(workspace["workspace_id"], workspace["connection"].id)
    with session_scope(session_factory) as s:
        resolved = s.get(Order, order.id)
        assert resolved.status == OrderStatus.REJECTED
        assert "never received" in resolved.rejection_reason


def test_emergency_stop_blocks_automated_and_cancels_pending(service, broker, workspace, feed):
    ws = workspace["workspace_id"]
    feed.set_price("ITC", D(420))
    resting = service.submit(ws, None, OrderInput("ITC", Side.BUY, OrderType.LIMIT, D(5), limit_price=D(410),
                                                  origin=OrderOrigin.STRATEGY, origin_ref="sma-1"))
    manual = service.submit(ws, "u", OrderInput("ITC", Side.BUY, OrderType.LIMIT, D(6), limit_price=D(410)))
    assert resting.status == manual.status == OrderStatus.OPEN

    result = service.emergency_stop(ws, "u")
    assert result["cancelled"] == [resting.id]  # manual order left alone

    blocked = service.submit(ws, None, buy(origin=OrderOrigin.AGENT, origin_ref="agent-1"))
    assert blocked.status == OrderStatus.REJECTED and "Emergency stop" in blocked.rejection_reason
    assert service.submit(ws, "u", buy(qty=D(1))).status == OrderStatus.FILLED  # manual still allowed


def test_stale_market_data_blocks_trading(service, workspace, feed):
    feed.set_price("INFY", D(1600), at=utcnow() - timedelta(minutes=5))
    order = service.submit(workspace["workspace_id"], None, buy(origin=OrderOrigin.STRATEGY))
    assert order.status == OrderStatus.REJECTED and "old" in order.rejection_reason


def test_partial_fills_reflected_in_positions(service, broker, workspace):
    broker.max_fill_quantity = D(3)
    order = service.submit(workspace["workspace_id"], "u", buy(qty=D(7)))
    assert order.status == OrderStatus.PARTIALLY_FILLED and order.filled_quantity == 3
    assert broker.get_positions()[0].quantity == 3
    broker.match_open_orders()
    broker.match_open_orders()
    service.reconcile(workspace["workspace_id"], workspace["connection"].id)
    assert broker.get_positions()[0].quantity == 7


def test_rejected_orders_have_auditable_reason(service, workspace, session_factory):
    order = service.submit(workspace["workspace_id"], "u", buy(qty=D(5000)))
    assert order.status == OrderStatus.REJECTED and order.rejection_reason
    assert count(session_factory, RiskViolation, order_id=order.id) >= 1


def test_external_broker_trades_are_detected(service, broker, workspace, session_factory):
    broker.place_order(OrderRequest("placed-in-broker-app", "TCS", "NSE", Side.BUY, OrderType.MARKET, D(1)))
    stats = service.reconcile(workspace["workspace_id"], workspace["connection"].id)
    assert stats["external"] == 1
    with session_scope(session_factory) as s:
        ext = s.scalars(select(Order).where(Order.origin == "external")).one()
        assert ext.status == OrderStatus.FILLED and ext.filled_quantity == 1


def test_paper_connection_orders_are_paper_mode(service, workspace):
    assert service.submit(workspace["workspace_id"], "u", buy()).mode == "paper"


def test_duplicate_rapid_order_is_blocked(service, workspace):
    service.submit(workspace["workspace_id"], None, buy(origin=OrderOrigin.STRATEGY))
    dup = service.submit(workspace["workspace_id"], None, buy(origin=OrderOrigin.STRATEGY))
    assert dup.status == OrderStatus.REJECTED and "Matches recent" in dup.rejection_reason
