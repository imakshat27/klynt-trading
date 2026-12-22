"""Central order management and execution (PRD 8.3, 8.4, 16, 26).

Every order — manual, strategy or agent — enters here. The flow is:

1. Persist the order as PENDING_RISK and run the deterministic risk engine.
2. Rejected: record violations, audit and emit `order.rejected`.
3. Passed: mark SUBMITTING and COMMIT before calling the broker, so a crash mid-call leaves
   a durable record to reconcile.
4. Call the broker with an idempotent client_order_id. A timeout marks the order UNKNOWN and
   triggers a lookup at the broker. It is never blindly resubmitted.
5. Apply the broker's view (status, fills) and emit events.

`reconcile` pulls the broker's order book and repairs drift: late fills, UNKNOWN submissions,
and trades placed outside Klynt (recorded with origin=external).
"""

from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.audit.log import audit
from backend.brokers.base.adapter import (
    BrokerAdapter,
    BrokerError,
    BrokerOrder,
    BrokerRejected,
    BrokerTimeout,
    OrderRequest,
)
from backend.core.database import session_scope, utcnow
from backend.core.domain import (
    ZERO,
    ActorType,
    ExecutionMode,
    OrderOrigin,
    OrderStatus,
    OrderType,
    Product,
    Side,
    new_id,
)
from backend.core.models import (
    BrokerConnection,
    Execution,
    Instrument,
    Order,
    RiskPolicy,
    RiskViolation,
)
from backend.core.runtime import Runtime
from backend.events.outbox import record_event
from backend.market_data.feed import Quote
from backend.portfolio.service import valuate
from backend.risk.engine import PolicySnapshot, ProposedOrder, RiskContext, evaluate

UNKNOWN_GRACE = timedelta(seconds=60)
_ORIGIN_ACTOR = {
    OrderOrigin.MANUAL: ActorType.USER,
    OrderOrigin.STRATEGY: ActorType.STRATEGY,
    OrderOrigin.AGENT: ActorType.AGENT,
    OrderOrigin.EXTERNAL: ActorType.SYSTEM,
}


class OrderError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class OrderInput:
    symbol: str
    side: Side
    order_type: OrderType
    quantity: Decimal
    limit_price: Decimal | None = None
    trigger_price: Decimal | None = None
    origin: OrderOrigin = OrderOrigin.MANUAL
    origin_ref: str | None = None
    client_order_id: str | None = None
    connection_id: str | None = None
    product: Product = Product.DELIVERY
    # The user who approved this exact order. Only backend/execution/approvals.py sets it.
    approved_by: str | None = None


def default_connection(session: Session, workspace_id: str) -> BrokerConnection:
    conn = session.scalars(
        select(BrokerConnection).where(
            BrokerConnection.workspace_id == workspace_id, BrokerConnection.is_default.is_(True)
        )
    ).first()
    if conn is None:
        raise OrderError("No broker connection configured", 409)
    return conn


def get_policy(session: Session, workspace_id: str) -> RiskPolicy:
    policy = session.get(RiskPolicy, workspace_id)
    if policy is None:
        policy = RiskPolicy(workspace_id=workspace_id)
        session.add(policy)
        session.flush()
    return policy


def order_payload(order: Order) -> dict:
    return {
        "order_id": order.id,
        "client_order_id": order.client_order_id,
        "symbol": order.symbol,
        "side": order.side,
        "order_type": order.order_type,
        "quantity": str(order.quantity),
        "limit_price": str(order.limit_price) if order.limit_price is not None else None,
        "trigger_price": str(order.trigger_price) if order.trigger_price is not None else None,
        "status": order.status,
        "filled_quantity": str(order.filled_quantity),
        "average_price": str(order.average_price) if order.average_price is not None else None,
        "origin": order.origin,
        "origin_ref": order.origin_ref,
        "mode": order.mode,
        "rejection_reason": order.rejection_reason,
    }


class ExecutionService:
    def __init__(self, runtime: Runtime) -> None:
        self.rt = runtime

    # -- submit ---------------------------------------------------------------------------
    def fresh_quote(self, connection_id: str | None, workspace_id: str, symbol: str) -> Quote | None:
        """A fresh live price, fetched before the order's database transaction opens: fetching may
        write the data-allowance count, and that must not wait on our own open transaction."""
        with session_scope(self.rt.session_factory) as s:
            conn = s.get(BrokerConnection, connection_id) if connection_id else None
            if conn is None:
                try:
                    conn = default_connection(s, workspace_id)
                except OrderError:
                    return None
            if conn.workspace_id != workspace_id:
                return None
        fresh = getattr(self.rt.broker(conn), "order_quote", None)
        return fresh(symbol) if fresh else None

    def submit(self, workspace_id: str, actor_id: str | None, data: OrderInput) -> Order:
        symbol = data.symbol.strip().upper()
        quote = self.fresh_quote(data.connection_id, workspace_id, symbol)
        with session_scope(self.rt.session_factory) as s:
            if data.client_order_id:
                existing = s.scalars(
                    select(Order).where(Order.client_order_id == data.client_order_id)
                ).first()
                if existing is not None:
                    if existing.workspace_id != workspace_id:
                        raise OrderError("client_order_id already in use", 409)
                    return existing  # idempotent replay of the same request

            conn = (
                s.get(BrokerConnection, data.connection_id)
                if data.connection_id
                else default_connection(s, workspace_id)
            )
            if conn is None or conn.workspace_id != workspace_id:
                raise OrderError("Unknown broker connection", 404)
            live = conn.mode == ExecutionMode.LIVE.value
            if live and data.origin.is_automated and not data.approved_by:
                # FYERS' API terms (clause 6) don't allow unattended live trading.
                raise OrderError("A strategy's order can only go live after you approve it", 403)
            instrument = s.scalars(select(Instrument).where(Instrument.symbol == symbol)).first()
            if instrument is None:
                raise OrderError(f"Unknown instrument {symbol}", 404)
            broker = self.rt.broker(conn)
            if not broker.is_connected():
                raise OrderError("Broker is disconnected; orders are suspended", 503)
            if data.order_type not in broker.get_capabilities().order_types:
                raise OrderError(f"{conn.broker} does not support {data.order_type} orders")

            order = Order(
                workspace_id=workspace_id,
                connection_id=conn.id,
                client_order_id=data.client_order_id or new_id("cid"),
                mode=conn.mode,
                origin=data.origin.value,
                origin_ref=data.origin_ref,
                correlation_id=new_id("corr"),
                symbol=symbol,
                exchange=instrument.exchange,
                side=data.side.value,
                order_type=data.order_type.value,
                quantity=data.quantity,
                limit_price=data.limit_price,
                trigger_price=data.trigger_price,
                product=data.product.value if live else None,
                status=OrderStatus.PENDING_RISK.value,
            )
            proposed = ProposedOrder(
                symbol=symbol,
                side=data.side,
                order_type=data.order_type,
                quantity=data.quantity,
                origin=data.origin,
                limit_price=data.limit_price,
                trigger_price=data.trigger_price,
            )
            ctx = self._risk_context(s, workspace_id, conn, broker, instrument, proposed, quote=quote)
            policy = PolicySnapshot.from_row(get_policy(s, workspace_id))
            decision = evaluate(proposed, policy, ctx)
            s.add(order)
            s.flush()

            actor_type = _ORIGIN_ACTOR[data.origin]
            if not decision.passed:
                order.status = OrderStatus.REJECTED.value
                order.rejection_reason = "; ".join(v.detail for v in decision.violations)
                for v in decision.violations:
                    s.add(RiskViolation(workspace_id=workspace_id, order_id=order.id, rule=v.rule, detail=v.detail))
                audit(s, workspace_id=workspace_id, actor_type=actor_type, actor_id=actor_id or data.origin_ref,
                      action="order.risk_rejected", correlation_id=order.correlation_id,
                      details={"order": order_payload(order), "risk": decision.as_dict()})
                self._emit(s, order, "order.rejected", extra={"risk": decision.as_dict()})
                return order

            order.status = OrderStatus.SUBMITTING.value
            audit(s, workspace_id=workspace_id, actor_type=actor_type, actor_id=actor_id or data.origin_ref,
                  action="order.submitted", correlation_id=order.correlation_id,
                  details={"order": order_payload(order), "risk": decision.as_dict()})
            order_id = order.id
            request = OrderRequest(
                client_order_id=order.client_order_id,
                symbol=symbol,
                exchange=instrument.exchange,
                side=data.side,
                order_type=data.order_type,
                quantity=data.quantity,
                limit_price=data.limit_price,
                trigger_price=data.trigger_price,
                product=data.product,
            )
        # Committed. Now talk to the broker outside any DB transaction.
        return self._send(order_id, broker, request)

    def _send(self, order_id: str, broker: BrokerAdapter, request: OrderRequest) -> Order:
        broker_order: BrokerOrder | None = None
        failure: str | None = None
        rejected = False
        try:
            broker_order = broker.place_order(request)
        except BrokerRejected as exc:
            rejected, failure = True, str(exc)
        except BrokerTimeout as exc:
            failure = str(exc)
            try:  # Did it reach the broker? Look it up; never resubmit blindly.
                broker_order = broker.get_order_by_client_id(request.client_order_id)
            except BrokerError:
                broker_order = None
        except BrokerError as exc:
            failure = str(exc)

        with session_scope(self.rt.session_factory) as s:
            order = s.get(Order, order_id)
            if broker_order is not None:
                self._apply(s, order, broker_order)
            elif rejected:
                order.status = OrderStatus.REJECTED.value
                order.rejection_reason = f"Broker rejected: {failure}"
                self._emit(s, order, "order.rejected")
                audit(s, workspace_id=order.workspace_id, actor_type=ActorType.SYSTEM, actor_id="execution",
                      action="order.broker_rejected", correlation_id=order.correlation_id,
                      details={"order_id": order.id, "reason": failure})
            else:
                order.status = OrderStatus.UNKNOWN.value
                order.rejection_reason = None
                self._emit(s, order, "order.unknown", extra={"error": failure})
                audit(s, workspace_id=order.workspace_id, actor_type=ActorType.SYSTEM, actor_id="execution",
                      action="order.submission_unknown", correlation_id=order.correlation_id,
                      details={"order_id": order.id, "error": failure})
            return order

    # -- cancel / modify ------------------------------------------------------------------
    def cancel(self, workspace_id: str, actor_id: str | None, order_id: str) -> Order:
        with session_scope(self.rt.session_factory) as s:
            order = self._own(s, workspace_id, order_id)
            if order.status not in (OrderStatus.OPEN.value, OrderStatus.PARTIALLY_FILLED.value):
                raise OrderError(f"Order is {order.status} and cannot be cancelled", 409)
            conn = s.get(BrokerConnection, order.connection_id)
            broker_order_id = order.broker_order_id
        broker = self.rt.broker(conn)
        try:
            result = broker.cancel_order(broker_order_id)
        except BrokerRejected as exc:
            self.reconcile(workspace_id, conn.id)
            raise OrderError(f"Broker refused cancellation: {exc}", 409) from exc
        with session_scope(self.rt.session_factory) as s:
            order = s.get(Order, order_id)
            self._apply(s, order, result)
            audit(s, workspace_id=workspace_id, actor_type=ActorType.USER, actor_id=actor_id,
                  action="order.cancel_requested", correlation_id=order.correlation_id,
                  details={"order_id": order_id, "status": order.status})
            return order

    def modify(
        self,
        workspace_id: str,
        actor_id: str | None,
        order_id: str,
        *,
        quantity: Decimal | None = None,
        limit_price: Decimal | None = None,
        trigger_price: Decimal | None = None,
    ) -> Order:
        with session_scope(self.rt.session_factory) as s:
            existing = self._own(s, workspace_id, order_id)
            connection_id, symbol = existing.connection_id, existing.symbol
        quote = self.fresh_quote(connection_id, workspace_id, symbol)
        with session_scope(self.rt.session_factory) as s:
            order = self._own(s, workspace_id, order_id)
            if order.status not in (OrderStatus.OPEN.value, OrderStatus.PARTIALLY_FILLED.value):
                raise OrderError(f"Order is {order.status} and cannot be modified", 409)
            conn = s.get(BrokerConnection, order.connection_id)
            broker = self.rt.broker(conn)
            instrument = s.scalars(select(Instrument).where(Instrument.symbol == order.symbol)).first()
            proposed = ProposedOrder(
                symbol=order.symbol,
                side=Side(order.side),
                order_type=OrderType(order.order_type),
                quantity=(quantity or order.quantity) - order.filled_quantity,
                origin=OrderOrigin(order.origin),
                limit_price=limit_price if limit_price is not None else order.limit_price,
                trigger_price=trigger_price if trigger_price is not None else order.trigger_price,
            )
            ctx = self._risk_context(s, workspace_id, conn, broker, instrument, proposed, exclude=order.id,
                                     quote=quote)
            # The order being modified already counts toward rate limits and blocked funds.
            ctx = replace(ctx, orders_today=0, orders_last_minute=0,
                          available_funds=ctx.available_funds + self._blocked_by(order))
            decision = evaluate(proposed, PolicySnapshot.from_row(get_policy(s, workspace_id)), ctx)
            if not decision.passed:
                raise OrderError("Modification rejected by risk: " + "; ".join(v.detail for v in decision.violations), 422)
            broker_order_id = order.broker_order_id
        try:
            result = broker.modify_order(broker_order_id, quantity=quantity, limit_price=limit_price,
                                         trigger_price=trigger_price)
        except BrokerRejected as exc:
            raise OrderError(f"Broker refused modification: {exc}", 409) from exc
        with session_scope(self.rt.session_factory) as s:
            order = s.get(Order, order_id)
            self._apply(s, order, result)
            audit(s, workspace_id=workspace_id, actor_type=ActorType.USER, actor_id=actor_id,
                  action="order.modified", correlation_id=order.correlation_id,
                  details={"order": order_payload(order)})
            return order

    # -- reconciliation -------------------------------------------------------------------
    def reconcile(self, workspace_id: str, connection_id: str) -> dict:
        """Match OMS orders to the broker's book (BRK-04, PRD 26)."""
        with session_scope(self.rt.session_factory) as s:
            conn = s.get(BrokerConnection, connection_id)
        broker = self.rt.broker(conn)
        broker_orders = broker.get_orders()
        stats = {"updated": 0, "external": 0, "unresolved_failed": 0}
        with session_scope(self.rt.session_factory) as s:
            by_cid = {
                o.client_order_id: o
                for o in s.scalars(select(Order).where(Order.connection_id == connection_id))
            }
            by_broker_id = {o.broker_order_id: o for o in by_cid.values() if o.broker_order_id}
            seen: set[str] = set()
            for bo in broker_orders:
                order = by_cid.get(bo.client_order_id or "") or by_broker_id.get(bo.broker_order_id)
                if order is None:
                    order = self._adopt_external(s, workspace_id, conn, bo)
                    stats["external"] += 1
                seen.add(order.id)
                if self._apply(s, order, bo):
                    stats["updated"] += 1
            cutoff = utcnow() - UNKNOWN_GRACE
            for order in by_cid.values():
                if order.id in seen or order.status not in (OrderStatus.UNKNOWN.value, OrderStatus.SUBMITTING.value):
                    continue
                if order.updated_at <= cutoff:
                    order.status = OrderStatus.REJECTED.value
                    order.rejection_reason = "Submission was never received by the broker"
                    self._emit(s, order, "order.rejected")
                    audit(s, workspace_id=workspace_id, actor_type=ActorType.SYSTEM, actor_id="reconciler",
                          action="order.reconciled_missing", correlation_id=order.correlation_id,
                          details={"order_id": order.id})
                    stats["unresolved_failed"] += 1
        return stats

    # -- emergency stop -------------------------------------------------------------------
    def emergency_stop(self, workspace_id: str, actor_id: str | None, engaged: bool = True) -> dict:
        """PRD 16.4: block new automated orders, cancel pending automated orders, record it.
        Existing positions are NOT liquidated."""
        cancelled, failed = [], []
        with session_scope(self.rt.session_factory) as s:
            policy = get_policy(s, workspace_id)
            policy.emergency_stop = engaged
            correlation = new_id("corr")
            audit(s, workspace_id=workspace_id, actor_type=ActorType.USER, actor_id=actor_id,
                  action="risk.emergency_stop" if engaged else "risk.emergency_stop_released",
                  correlation_id=correlation, details={})
            record_event(s, event_type="risk.emergency_stop", workspace_id=workspace_id,
                         correlation_id=correlation, source="risk_engine", payload={"engaged": engaged})
            targets = []
            if engaged:
                targets = [
                    o.id
                    for o in s.scalars(
                        select(Order).where(
                            Order.workspace_id == workspace_id,
                            Order.status.in_([OrderStatus.OPEN.value, OrderStatus.PARTIALLY_FILLED.value]),
                            Order.origin.in_([OrderOrigin.STRATEGY.value, OrderOrigin.AGENT.value]),
                        )
                    )
                ]
        for oid in targets:
            try:
                self.cancel(workspace_id, actor_id, oid)
                cancelled.append(oid)
            except OrderError as exc:
                failed.append({"order_id": oid, "error": str(exc)})
        if engaged:  # paper strategies stay paused until resumed by hand
            self.rt.strategies.pause_all(workspace_id, actor_id, "Emergency stop")
        return {"engaged": engaged, "cancelled": cancelled, "failed": failed}

    # -- helpers --------------------------------------------------------------------------
    def _own(self, s: Session, workspace_id: str, order_id: str) -> Order:
        order = s.get(Order, order_id)
        if order is None or order.workspace_id != workspace_id:
            raise OrderError("Order not found", 404)
        return order

    @staticmethod
    def _blocked_by(order: Order) -> Decimal:
        if order.side != Side.BUY.value:
            return ZERO
        return (order.quantity - order.filled_quantity) * (order.limit_price or ZERO)

    def _risk_context(
        self,
        s: Session,
        workspace_id: str,
        conn: BrokerConnection,
        broker: BrokerAdapter,
        instrument: Instrument,
        proposed: ProposedOrder,
        exclude: str | None = None,
        quote: Quote | None = None,
    ) -> RiskContext:
        now = utcnow()
        policy = get_policy(s, workspace_id)
        portfolio = valuate(s, conn, broker)
        position = next((p.quantity for p in portfolio.positions if p.symbol == proposed.symbol), ZERO)
        counted = Order.status != OrderStatus.REJECTED.value

        def count_since(delta: timedelta) -> int:
            return s.scalar(
                select(func.count()).select_from(Order).where(
                    Order.workspace_id == workspace_id, counted, Order.created_at >= now - delta
                )
            ) or 0

        dup_q = select(Order.id).where(
            Order.workspace_id == workspace_id,
            Order.symbol == proposed.symbol,
            Order.side == proposed.side.value,
            Order.quantity == proposed.quantity,
            Order.origin == proposed.origin.value,
            Order.status.notin_([OrderStatus.REJECTED.value, OrderStatus.CANCELLED.value]),
            Order.created_at >= now - timedelta(seconds=policy.duplicate_window_seconds),
        )
        if exclude:
            dup_q = dup_q.where(Order.id != exclude)
        return RiskContext(
            now=now,
            # Live brokers may cache prices between polls; the caller passes a fresh one for them.
            quote=quote or broker.get_quote(proposed.symbol),
            position_quantity=position,
            available_funds=portfolio.available_funds,
            orders_today=count_since(timedelta(days=1)),
            orders_last_minute=count_since(timedelta(minutes=1)),
            daily_pnl=portfolio.day_pnl,
            duplicate_of=s.scalars(dup_q.limit(1)).first(),
            lot_size=instrument.lot_size,
            tick_size=instrument.tick_size,
        )

    def _apply(self, s: Session, order: Order, bo: BrokerOrder) -> bool:
        """Apply the broker's view to the OMS order. Returns True if anything changed."""
        changed = False
        if order.broker_order_id != bo.broker_order_id:
            order.broker_order_id = bo.broker_order_id
            changed = True
        known = set(s.scalars(select(Execution.broker_execution_id).where(Execution.order_id == order.id)))
        new_fills = [f for f in bo.fills if f.broker_execution_id not in known]
        for f in new_fills:
            s.add(Execution(order_id=order.id, broker_execution_id=f.broker_execution_id, symbol=order.symbol,
                            side=order.side, quantity=f.quantity, price=f.price, executed_at=f.executed_at))
        previous = order.status
        if (order.status, order.filled_quantity, order.average_price) != (
            bo.status.value, bo.filled_quantity, bo.average_price
        ):
            order.status = bo.status.value
            order.filled_quantity = bo.filled_quantity
            order.average_price = bo.average_price
            order.rejection_reason = bo.rejection_reason
            changed = True
        # Order terms change independently of status (a modified order usually stays OPEN).
        if (order.quantity, order.limit_price, order.trigger_price) != (bo.quantity, bo.limit_price, bo.trigger_price):
            order.quantity = bo.quantity
            order.limit_price = bo.limit_price
            order.trigger_price = bo.trigger_price
            changed = True
        if new_fills:
            for f in new_fills:
                self._emit(s, order, "order.filled" if order.status == OrderStatus.FILLED.value else "order.partially_filled",
                           extra={"fill": {"execution_id": f.broker_execution_id, "quantity": str(f.quantity),
                                           "price": str(f.price)}})
            audit(s, workspace_id=order.workspace_id, actor_type=ActorType.SYSTEM, actor_id="execution",
                  action="order.executions_recorded", correlation_id=order.correlation_id,
                  details={"order_id": order.id, "fills": [
                      {"id": f.broker_execution_id, "qty": f.quantity, "price": f.price} for f in new_fills]})
        elif changed and order.status != previous:
            self._emit(s, order, f"order.{order.status.lower()}")
        if changed:
            s.flush()
        return changed or bool(new_fills)

    def _adopt_external(self, s: Session, workspace_id: str, conn: BrokerConnection, bo: BrokerOrder) -> Order:
        order = Order(
            workspace_id=workspace_id,
            connection_id=conn.id,
            client_order_id=bo.client_order_id or new_id("ext"),
            mode=conn.mode,
            origin=OrderOrigin.EXTERNAL.value,
            correlation_id=new_id("corr"),
            symbol=bo.symbol,
            exchange=bo.exchange,
            side=bo.side.value,
            order_type=bo.order_type.value,
            quantity=bo.quantity,
            limit_price=bo.limit_price,
            trigger_price=bo.trigger_price,
            status=OrderStatus.OPEN.value,
            broker_order_id=bo.broker_order_id,
        )
        s.add(order)
        s.flush()
        audit(s, workspace_id=workspace_id, actor_type=ActorType.SYSTEM, actor_id="reconciler",
              action="order.external_detected", correlation_id=order.correlation_id,
              details={"broker_order_id": bo.broker_order_id, "symbol": bo.symbol})
        return order

    def _emit(self, s: Session, order: Order, event_type: str, extra: dict | None = None) -> None:
        record_event(s, event_type=event_type, workspace_id=order.workspace_id,
                     correlation_id=order.correlation_id, source="execution_service",
                     payload={**order_payload(order), **(extra or {})})
