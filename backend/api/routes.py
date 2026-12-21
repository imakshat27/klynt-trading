"""REST API v1 (PRD 21.1) for Phase 0/1: setup, auth, market, orders, portfolio, risk, audit."""

import hmac
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from backend.api import schemas as S
from backend.api.deps import (
    SESSION_COOKIE,
    Principal,
    current_user,
    get_runtime,
    get_session,
)
from backend.audit.log import audit, verify_chain
from backend.auth.ratelimit import LoginThrottle
from backend.auth.security import (
    DUMMY_HASH,
    hash_password,
    hash_token,
    new_session_token,
    verify_password,
)
from backend.brokers.paper.broker import ensure_paper_account
from backend.core.config import settings
from backend.core.database import utcnow
from backend.core.domain import ActorType, ExecutionMode, OrderOrigin, OrderType, Side
from backend.core.models import (
    AuditEvent,
    AuthSession,
    BrokerConnection,
    Execution,
    Instrument,
    Order,
    RiskPolicy,
    RiskViolation,
    User,
    Watchlist,
    Workspace,
)
from backend.core.runtime import Runtime
from backend.execution.service import (
    ExecutionService,
    OrderError,
    OrderInput,
    default_connection,
    get_policy,
)
from backend.market_data.feed import DEMO_INSTRUMENTS, SUPPORTED_INTERVALS
from backend.portfolio.service import valuate

router = APIRouter(prefix="/api/v1")
login_throttle = LoginThrottle(settings.login_max_failures, settings.login_window_seconds)


def _order_error(exc: OrderError) -> HTTPException:
    return HTTPException(exc.status_code, str(exc))


def _issue_session(session: Session, user: User, response: Response) -> S.TokenResponse:
    token = new_session_token()
    expires = utcnow() + timedelta(hours=settings.session_ttl_hours)
    session.add(AuthSession(user_id=user.id, token_hash=hash_token(token), expires_at=expires))
    response.set_cookie(
        SESSION_COOKIE, token, httponly=True, samesite="strict", secure=settings.cookie_secure,
        max_age=settings.session_ttl_hours * 3600, path="/",
    )
    return S.TokenResponse(token=token, expires_at=expires, user_id=user.id, workspace_id=user.workspace_id)


# --- setup & auth -------------------------------------------------------------------------


@router.get("/setup/status", tags=["auth"])
def setup_status(session: Session = Depends(get_session)) -> dict:
    return {"needs_setup": session.scalar(select(func.count()).select_from(User)) == 0}


@router.post("/setup", tags=["auth"], status_code=201)
def setup(
    body: S.SetupRequest,
    response: Response,
    session: Session = Depends(get_session),
    runtime: Runtime = Depends(get_runtime),
) -> S.TokenResponse:
    """First-run wizard backend (AUTH-01/03/04): admin, workspace, paper account, instruments.

    When KLYNT_SETUP_TOKEN is set (required for any internet-facing deployment), the request
    must carry it, so whoever reaches a fresh instance first cannot claim it."""
    expected = settings.klynt_setup_token.get_secret_value() if settings.klynt_setup_token else None
    if expected and not hmac.compare_digest((body.setup_token or "").encode(), expected.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "A valid setup token is required")
    if session.scalar(select(func.count()).select_from(User)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Setup has already been completed")
    ws = Workspace(name=body.workspace_name)
    session.add(ws)
    session.flush()
    user = User(workspace_id=ws.id, email=body.email.lower(), password_hash=hash_password(body.password), is_admin=True)
    conn = BrokerConnection(workspace_id=ws.id, broker="paper", mode=ExecutionMode.PAPER.value,
                            label="Paper trading", is_default=True)
    session.add_all([user, conn, RiskPolicy(workspace_id=ws.id)])
    session.flush()
    ensure_paper_account(session, conn.id, body.paper_starting_cash)
    existing = set(session.scalars(select(Instrument.symbol)))
    for symbol, name, sector, _ in DEMO_INSTRUMENTS:
        if symbol not in existing:
            session.add(Instrument(symbol=symbol, exchange="NSE", name=name, sector=sector))
    audit(session, workspace_id=ws.id, actor_type=ActorType.USER, actor_id=user.id, action="setup.completed",
          details={"email": user.email, "paper_starting_cash": body.paper_starting_cash})
    result = _issue_session(session, user, response)
    session.commit()
    runtime.broker(conn)
    return result


@router.post("/auth/login", tags=["auth"])
def login(body: S.LoginRequest, request: Request, response: Response,
          session: Session = Depends(get_session)) -> S.TokenResponse:
    email = body.email.lower()
    keys = (f"ip:{request.client.host if request.client else 'unknown'}", f"email:{email}")
    wait = login_throttle.retry_after(*keys)
    if wait:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed logins; try again later",
                            headers={"Retry-After": str(wait)})
    user = session.scalars(select(User).where(User.email == email)).first()
    ok = verify_password(body.password, user.password_hash if user else DUMMY_HASH)
    if not (user and ok):
        login_throttle.record_failure(*keys)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    login_throttle.reset(f"email:{email}")
    audit(session, workspace_id=user.workspace_id, actor_type=ActorType.USER, actor_id=user.id, action="auth.login")
    return _issue_session(session, user, response)


@router.post("/auth/logout", tags=["auth"], status_code=204)
def logout(response: Response, me: Principal = Depends(current_user), session: Session = Depends(get_session)) -> None:
    row = session.get(AuthSession, me.session_id)
    row.revoked_at = utcnow()
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/auth/me", tags=["auth"])
def whoami(me: Principal = Depends(current_user)) -> S.MeResponse:
    return S.MeResponse(user_id=me.user_id, email=me.email, workspace_id=me.workspace_id, is_admin=me.is_admin)


# --- instruments & market data ------------------------------------------------------------


@router.get("/instruments", tags=["market"])
def search_instruments(
    q: str = Query("", max_length=40),
    symbols: str = Query("", max_length=2000, description="Exact symbols to look up, comma-separated"),
    limit: int = Query(20, ge=1, le=100),
    me: Principal = Depends(current_user),
    session: Session = Depends(get_session),
    runtime: Runtime = Depends(get_runtime),
) -> list[S.InstrumentOut]:
    """Search NSE stocks, best matches first, or look up exact symbols (for names on screen).
    There are a couple of thousand in live mode, so the browser asks as you type rather than
    downloading them all."""
    stmt = select(Instrument).limit(limit)
    market = runtime.market_for(default_connection(session, me.workspace_id))
    if market.simulated:  # paper mode can only price the simulated stocks
        stmt = stmt.where(Instrument.symbol.in_(runtime.feed.symbols))
    wanted = [x.strip().upper() for x in symbols.split(",") if x.strip()][:100]
    if wanted:
        stmt = stmt.where(Instrument.symbol.in_(wanted)).limit(len(wanted))
    needle = q.strip().upper()
    if needle:
        sym, name = func.upper(Instrument.symbol), func.upper(Instrument.name)
        stmt = stmt.where(or_(sym.like(f"%{needle}%"), name.like(f"%{needle}%"))).order_by(
            case(  # TCS before TCSBANK before "...TCS..." in a name
                (sym == needle, 0),
                (sym.like(f"{needle}%"), 1),
                (or_(name.like(f"{needle}%"), name.like(f"% {needle}%")), 2),
                else_=3,
            ),
            func.length(Instrument.symbol),
            Instrument.symbol,
        )
    else:
        stmt = stmt.order_by(Instrument.symbol)
    return [S.InstrumentOut.model_validate(i) for i in session.scalars(stmt)]


@router.get("/market/quotes", tags=["market"])
def quotes(
    symbols: str = Query(..., max_length=2000, description="Comma-separated symbols, e.g. INFY,TCS"),
    me: Principal = Depends(current_user),
    session: Session = Depends(get_session),
    runtime: Runtime = Depends(get_runtime),
) -> list[S.QuoteOut]:
    """Quotes for several symbols in one request (watchlists). Unknown symbols are skipped."""
    wanted = list(dict.fromkeys(s.strip().upper() for s in symbols.split(",") if s.strip()))[:100]
    market = runtime.market_for(default_connection(session, me.workspace_id))
    wanted = [s for s in wanted if market.knows(s)]
    found = market.get_quotes(wanted) if hasattr(market, "get_quotes") else [market.get_quote(s) for s in wanted]
    return [S.QuoteOut.model_validate(q, from_attributes=True) for q in found if q is not None]


@router.get("/market/quotes/{symbol}", tags=["market"])
def quote(symbol: str, me: Principal = Depends(current_user), session: Session = Depends(get_session),
          runtime: Runtime = Depends(get_runtime)) -> S.QuoteOut:
    market = runtime.market_for(default_connection(session, me.workspace_id))
    q = market.get_quote(symbol.upper()) if market.knows(symbol) else None
    if q is None:
        raise HTTPException(404, "No quote for symbol")
    return S.QuoteOut.model_validate(q, from_attributes=True)


@router.get("/market/candles", tags=["market"])
def candles(
    symbol: str,
    interval: int = Query(60, description="Seconds per candle: 60, 300, 900 or 3600"),
    limit: int = Query(200, ge=1, le=1000),
    me: Principal = Depends(current_user),
    session: Session = Depends(get_session),
    runtime: Runtime = Depends(get_runtime),
) -> list[S.CandleOut]:
    if interval not in SUPPORTED_INTERVALS:
        raise HTTPException(422, f"interval must be one of {', '.join(map(str, SUPPORTED_INTERVALS))}")
    market = runtime.market_for(default_connection(session, me.workspace_id))
    rows = market.get_candles(symbol.upper(), interval, limit) if market.knows(symbol) else []
    if not rows:
        raise HTTPException(404, "No data for symbol")
    return [S.CandleOut.model_validate(c, from_attributes=True) for c in rows]


@router.get("/watchlists", tags=["market"])
def list_watchlists(me: Principal = Depends(current_user), session: Session = Depends(get_session)) -> list[S.WatchlistOut]:
    rows = session.scalars(select(Watchlist).where(Watchlist.workspace_id == me.workspace_id))
    return [S.WatchlistOut.model_validate(w) for w in rows]


@router.post("/watchlists", tags=["market"], status_code=201)
def create_watchlist(body: S.WatchlistIn, me: Principal = Depends(current_user),
                     session: Session = Depends(get_session)) -> S.WatchlistOut:
    wl = Watchlist(workspace_id=me.workspace_id, name=body.name, symbols=[s.upper() for s in body.symbols])
    session.add(wl)
    session.flush()
    return S.WatchlistOut.model_validate(wl)


@router.put("/watchlists/{watchlist_id}", tags=["market"])
def update_watchlist(watchlist_id: str, body: S.WatchlistIn, me: Principal = Depends(current_user),
                     session: Session = Depends(get_session)) -> S.WatchlistOut:
    wl = session.get(Watchlist, watchlist_id)
    if wl is None or wl.workspace_id != me.workspace_id:
        raise HTTPException(404, "Watchlist not found")
    wl.name, wl.symbols = body.name, [s.upper() for s in body.symbols]
    return S.WatchlistOut.model_validate(wl)


@router.delete("/watchlists/{watchlist_id}", tags=["market"], status_code=204)
def delete_watchlist(watchlist_id: str, me: Principal = Depends(current_user), session: Session = Depends(get_session)) -> None:
    wl = session.get(Watchlist, watchlist_id)
    if wl is None or wl.workspace_id != me.workspace_id:
        raise HTTPException(404, "Watchlist not found")
    session.delete(wl)


# --- orders -------------------------------------------------------------------------------


@router.get("/orders", tags=["orders"])
def list_orders(
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=500),
    me: Principal = Depends(current_user),
    session: Session = Depends(get_session),
) -> list[S.OrderOut]:
    stmt = select(Order).where(Order.workspace_id == me.workspace_id).order_by(Order.created_at.desc()).limit(limit)
    if status_filter:
        stmt = stmt.where(Order.status == status_filter.upper())
    return [S.OrderOut.model_validate(o) for o in session.scalars(stmt)]


@router.post("/orders", tags=["orders"], status_code=201)
def place_order(body: S.OrderIn, me: Principal = Depends(current_user),
                runtime: Runtime = Depends(get_runtime)) -> S.OrderOut:
    """Manual order entry. Strategies and agents use internal services, never this endpoint
    with elevated origin; the origin here is always `manual`."""
    try:
        order = ExecutionService(runtime).submit(me.workspace_id, me.user_id, OrderInput(
            symbol=body.symbol, side=body.side, order_type=body.order_type, quantity=body.quantity,
            limit_price=body.limit_price, trigger_price=body.trigger_price, origin=OrderOrigin.MANUAL,
            client_order_id=body.client_order_id, connection_id=body.connection_id, product=body.product,
        ))
    except OrderError as exc:
        raise _order_error(exc) from exc
    return S.OrderOut.model_validate(order)


@router.get("/orders/{order_id}", tags=["orders"])
def get_order(order_id: str, me: Principal = Depends(current_user), session: Session = Depends(get_session)) -> dict:
    order = session.get(Order, order_id)
    if order is None or order.workspace_id != me.workspace_id:
        raise HTTPException(404, "Order not found")
    execs = session.scalars(select(Execution).where(Execution.order_id == order_id).order_by(Execution.executed_at))
    violations = session.scalars(select(RiskViolation).where(RiskViolation.order_id == order_id))
    return {
        "order": S.OrderOut.model_validate(order).model_dump(mode="json"),
        "executions": [S.ExecutionOut.model_validate(e).model_dump(mode="json") for e in execs],
        "risk_violations": [S.RiskViolationOut.model_validate(v).model_dump(mode="json") for v in violations],
    }


@router.patch("/orders/{order_id}", tags=["orders"])
def modify_order(order_id: str, body: S.OrderModify, me: Principal = Depends(current_user),
                 runtime: Runtime = Depends(get_runtime)) -> S.OrderOut:
    try:
        order = ExecutionService(runtime).modify(me.workspace_id, me.user_id, order_id, quantity=body.quantity,
                                                 limit_price=body.limit_price, trigger_price=body.trigger_price)
    except OrderError as exc:
        raise _order_error(exc) from exc
    return S.OrderOut.model_validate(order)


@router.post("/orders/{order_id}/cancel", tags=["orders"])
def cancel_order(order_id: str, me: Principal = Depends(current_user), runtime: Runtime = Depends(get_runtime)) -> S.OrderOut:
    try:
        order = ExecutionService(runtime).cancel(me.workspace_id, me.user_id, order_id)
    except OrderError as exc:
        raise _order_error(exc) from exc
    return S.OrderOut.model_validate(order)


@router.post("/positions/{symbol}/close", tags=["orders"], status_code=201)
def close_position(symbol: str, me: Principal = Depends(current_user), runtime: Runtime = Depends(get_runtime),
                   session: Session = Depends(get_session)) -> S.OrderOut:
    """TERM-10: market order for the opposite of the current position."""
    conn = default_connection(session, me.workspace_id)
    pos = next((p for p in runtime.broker(conn).get_positions() if p.symbol == symbol.upper()), None)
    if pos is None or pos.quantity == 0:
        raise HTTPException(404, "No open position")
    try:
        order = ExecutionService(runtime).submit(me.workspace_id, me.user_id, OrderInput(
            symbol=pos.symbol, side=Side.SELL if pos.quantity > 0 else Side.BUY, order_type=OrderType.MARKET,
            quantity=abs(pos.quantity), origin=OrderOrigin.MANUAL,
        ))
    except OrderError as exc:
        raise _order_error(exc) from exc
    return S.OrderOut.model_validate(order)


@router.get("/executions", tags=["orders"])
def list_executions(limit: int = Query(100, ge=1, le=500), me: Principal = Depends(current_user),
                    session: Session = Depends(get_session)) -> list[S.ExecutionOut]:
    stmt = (select(Execution).join(Order, Order.id == Execution.order_id)
            .where(Order.workspace_id == me.workspace_id).order_by(Execution.executed_at.desc()).limit(limit))
    return [S.ExecutionOut.model_validate(e) for e in session.scalars(stmt)]


# --- portfolio ----------------------------------------------------------------------------


@router.get("/portfolio", tags=["portfolio"])
def portfolio(me: Principal = Depends(current_user), session: Session = Depends(get_session),
              runtime: Runtime = Depends(get_runtime)) -> S.PortfolioOut:
    conn = default_connection(session, me.workspace_id)
    view = valuate(session, conn, runtime.broker(conn))
    return S.PortfolioOut.model_validate(view, from_attributes=True)


@router.get("/positions", tags=["portfolio"])
def positions(me: Principal = Depends(current_user), session: Session = Depends(get_session),
              runtime: Runtime = Depends(get_runtime)) -> list[S.PositionOut]:
    conn = default_connection(session, me.workspace_id)
    view = valuate(session, conn, runtime.broker(conn))
    return [S.PositionOut.model_validate(p, from_attributes=True) for p in view.positions if p.quantity != 0]


# --- risk ---------------------------------------------------------------------------------


@router.get("/risk", tags=["risk"])
def get_risk(me: Principal = Depends(current_user), session: Session = Depends(get_session)) -> S.RiskPolicyOut:
    return S.RiskPolicyOut.model_validate(get_policy(session, me.workspace_id))


@router.patch("/risk", tags=["risk"])
def update_risk(body: S.RiskPolicyUpdate, me: Principal = Depends(current_user),
                session: Session = Depends(get_session)) -> S.RiskPolicyOut:
    policy = get_policy(session, me.workspace_id)
    changes = body.model_dump(exclude_none=True)
    for key, value in changes.items():
        if key in ("allowed_symbols", "blocked_symbols"):
            value = [s.upper() for s in value]
        setattr(policy, key, value)
    audit(session, workspace_id=me.workspace_id, actor_type=ActorType.USER, actor_id=me.user_id,
          action="risk.policy_updated", details=changes)
    return S.RiskPolicyOut.model_validate(policy)


@router.post("/risk/emergency-stop", tags=["risk"])
def emergency_stop(body: S.EmergencyStopIn, me: Principal = Depends(current_user),
                   runtime: Runtime = Depends(get_runtime)) -> dict:
    return ExecutionService(runtime).emergency_stop(me.workspace_id, me.user_id, body.engaged)


@router.get("/risk/violations", tags=["risk"])
def risk_violations(limit: int = Query(100, ge=1, le=500), me: Principal = Depends(current_user),
                    session: Session = Depends(get_session)) -> list[S.RiskViolationOut]:
    stmt = (select(RiskViolation).where(RiskViolation.workspace_id == me.workspace_id)
            .order_by(RiskViolation.created_at.desc()).limit(limit))
    return [S.RiskViolationOut.model_validate(v) for v in session.scalars(stmt)]


# --- audit & system -----------------------------------------------------------------------


@router.get("/audit", tags=["audit"])
def audit_log(
    action: str | None = None,
    correlation_id: str | None = None,
    limit: int = Query(100, ge=1, le=1000),
    me: Principal = Depends(current_user),
    session: Session = Depends(get_session),
) -> list[S.AuditEventOut]:
    stmt = select(AuditEvent).where(AuditEvent.workspace_id == me.workspace_id).order_by(AuditEvent.seq.desc()).limit(limit)
    if action:
        stmt = stmt.where(AuditEvent.action == action)
    if correlation_id:
        stmt = stmt.where(AuditEvent.correlation_id == correlation_id)
    return [S.AuditEventOut.model_validate(e) for e in session.scalars(stmt)]


@router.get("/audit/verify", tags=["audit"])
def audit_verify(_: Principal = Depends(current_user), session: Session = Depends(get_session)) -> dict:
    ok, bad = verify_chain(session)
    return {"intact": ok, "first_broken_seq": bad}


@router.get("/system/health", tags=["system"])
def system_health(me: Principal = Depends(current_user), session: Session = Depends(get_session),
                  runtime: Runtime = Depends(get_runtime)) -> dict:
    conn = default_connection(session, me.workspace_id)
    broker = runtime.broker(conn)
    policy = get_policy(session, me.workspace_id)
    market = runtime.market_for(conn)
    if market.simulated:
        sample = runtime.feed.get_quote(runtime.feed.symbols[0]) if runtime.feed.symbols else None
        age = sample.age_seconds() if sample else None
        feed = {"simulated": True, "source": "simulated", "last_tick_age_seconds": age,
                "fresh": age is not None and age <= policy.max_quote_age_seconds}
    else:
        live = market.status()
        age = (utcnow() - live["last_poll_at"]).total_seconds() if live["last_poll_at"] else None
        # Nothing polled yet (no stock open anywhere) isn't stale; an overdue poll or a problem is.
        window = max(policy.max_quote_age_seconds, 2 * (live["poll_seconds"] or 0))
        feed = {**live, "last_tick_age_seconds": age,
                "fresh": live["problem"] is None and (age is None or age <= window)}
    return {
        "broker": {"connection_id": conn.id, "broker": conn.broker, "mode": conn.mode,
                   "connected": broker.is_connected()},
        "market_feed": feed,
        "risk_engine": {"operational": True, "emergency_stop": policy.emergency_stop},
        "market_loop": getattr(runtime, "loop_status", "not running"),
    }
