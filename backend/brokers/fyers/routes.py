"""HTTP endpoints for the FYERS connection.

    GET    /api/v1/brokers                  what is connected (paper + FYERS)
    PUT    /api/v1/brokers/fyers            save App ID + Secret Key (encrypted)
    POST   /api/v1/brokers/fyers/login      start today's login -> FYERS login URL
    GET    /api/v1/brokers/fyers/callback   FYERS sends the browser back here
    POST   /api/v1/brokers/fyers/logout     revoke today's token
    DELETE /api/v1/brokers/fyers            forget the connection entirely
    GET    /api/v1/brokers/fyers/account    funds, holdings, today's positions (read-only)
"""

from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal
from urllib.parse import urlencode

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    status,
)
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.api.deps import Principal, current_user, get_runtime, get_session
from backend.audit.log import audit
from backend.brokers.fyers import service as fyers
from backend.brokers.fyers.client import FyersError, FyersSessionExpired, authorize_url
from backend.brokers.fyers.instruments import sync_instruments
from backend.core.config import settings
from backend.core.domain import ActorType, ExecutionMode, new_id
from backend.core.models import BrokerConnection
from backend.core.runtime import Runtime
from backend.events.outbox import record_event
from backend.streaming.hub import PAPER

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/brokers", tags=["brokers"])
CALLBACK_PATH = "/api/v1/brokers/fyers/callback"


class FyersCredentialsIn(BaseModel):
    app_id: str = Field(min_length=5, max_length=40)
    secret: str = Field(min_length=6, max_length=200)


class FyersStatusOut(BaseModel):
    broker: str
    status: str
    app_id: str | None = None
    connected_as: str | None = None
    token_expires_at: datetime | None = None
    redirect_uri: str


class ConnectionOut(BaseModel):
    id: str
    broker: str
    mode: str
    label: str
    is_default: bool


class BrokersOut(BaseModel):
    connections: list[ConnectionOut]
    fyers: FyersStatusOut


class ModeIn(BaseModel):
    mode: ExecutionMode
    confirm: str | None = None


class ModeOut(BaseModel):
    mode: ExecutionMode
    connection_id: str


class LoginOut(BaseModel):
    url: str


class FundsOut(BaseModel):
    available: Decimal
    utilized: Decimal
    total: Decimal
    realized_pnl: Decimal


class HoldingOut(BaseModel):
    symbol: str
    exchange: str
    quantity: Decimal
    average_price: Decimal
    last_price: Decimal
    market_value: Decimal
    pnl: Decimal


class PositionOut(BaseModel):
    symbol: str
    exchange: str
    product: str | None
    quantity: Decimal
    average_price: Decimal
    last_price: Decimal
    realized_pnl: Decimal
    unrealized_pnl: Decimal
    pnl: Decimal


class FyersAccountOut(BaseModel):
    funds: FundsOut | None
    holdings: list[HoldingOut]
    holdings_value: Decimal
    holdings_invested: Decimal
    holdings_pnl: Decimal
    positions: list[PositionOut]
    positions_pnl: Decimal
    fetched_at: datetime
    # Parts FYERS couldn't provide this time ("funds", "holdings", "positions") and why.
    unavailable: dict[str, str] = {}


def redirect_uri(request: Request) -> str:
    """The exact URL to register as the app's Redirect URL in the FYERS dashboard. Behind Caddy
    (prod) or the Next dev proxy, the public scheme/host arrive in X-Forwarded-* headers."""
    if settings.public_url:
        return settings.public_url.rstrip("/") + CALLBACK_PATH
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = request.headers.get("x-forwarded-host", request.headers.get("host", request.url.netloc)).split(",")[0].strip()
    return f"{proto}://{host}{CALLBACK_PATH}"


def _status(request: Request, conn: BrokerConnection | None) -> FyersStatusOut:
    return FyersStatusOut(**fyers.status(conn), redirect_uri=redirect_uri(request))


@router.get("")
def list_brokers(request: Request, me: Principal = Depends(current_user),
                 session: Session = Depends(get_session)) -> BrokersOut:
    conns = session.scalars(select(BrokerConnection).where(BrokerConnection.workspace_id == me.workspace_id)
                            .order_by(BrokerConnection.created_at)).all()
    return BrokersOut(
        connections=[ConnectionOut(id=c.id, broker=c.broker, mode=c.mode, label=c.label, is_default=c.is_default)
                     for c in conns],
        fyers=_status(request, fyers.get_connection(session, me.workspace_id)),
    )


@router.put("/fyers")
def save_fyers(body: FyersCredentialsIn, request: Request, me: Principal = Depends(current_user),
               session: Session = Depends(get_session)) -> FyersStatusOut:
    try:
        conn = fyers.save_credentials(session, me.workspace_id, body.app_id, body.secret)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    audit(session, workspace_id=me.workspace_id, actor_type=ActorType.USER, actor_id=me.user_id,
          action="broker.credentials_saved", details={"broker": "fyers", "app_id": fyers.read(conn)["app_id"]})
    return _status(request, conn)


@router.post("/fyers/login")
def start_fyers_login(request: Request, me: Principal = Depends(current_user),
                      session: Session = Depends(get_session)) -> LoginOut:
    try:
        app_id, state = fyers.start_login(session, me.workspace_id)
    except fyers.FyersNotConnected as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    return LoginOut(url=authorize_url(app_id, redirect_uri(request), state))


@router.get("/fyers/callback", include_in_schema=False)
def fyers_callback(tasks: BackgroundTasks, state: str = Query("", max_length=200), auth_code: str = Query("", max_length=4000),
                   s: str = Query(""), message: str = Query("", max_length=300),
                   session: Session = Depends(get_session),
                   runtime: Runtime = Depends(get_runtime)) -> RedirectResponse:
    """No Klynt session here: the state value proves this login was started from Klynt."""
    def back(**params: str) -> RedirectResponse:
        return RedirectResponse(f"/brokers?{urlencode(params)}", status_code=status.HTTP_303_SEE_OTHER)

    if s == "error" or not auth_code or not state:
        return back(fyers="error", reason=message or "FYERS didn't complete the login")
    try:
        conn = fyers.complete_login(session, runtime.http, state, auth_code)
    except FyersError as exc:
        session.commit()  # keep the consumed state, so the same link can't be replayed
        logger.warning("FYERS login failed: %s", exc)
        return back(fyers="error", reason=str(exc))
    audit(session, workspace_id=conn.workspace_id, actor_type=ActorType.USER, actor_id=None,
          action="broker.connected", details={"broker": "fyers"})
    session.commit()  # before the background load below, which writes to the database too
    tasks.add_task(_load_stock_list, runtime)  # runs after the redirect is sent
    return back(fyers="connected")


def _load_stock_list(runtime: Runtime) -> None:
    try:
        sync_instruments(runtime.session_factory, runtime.http)
    except Exception:  # the daily sync tries again; search falls back to known stocks
        logger.exception("Loading FYERS' stock list failed")


@router.post("/fyers/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout_fyers(me: Principal = Depends(current_user), session: Session = Depends(get_session),
                 runtime: Runtime = Depends(get_runtime)) -> None:
    fyers.disconnect(session, me.workspace_id, runtime.http)
    audit(session, workspace_id=me.workspace_id, actor_type=ActorType.USER, actor_id=me.user_id,
          action="broker.disconnected", details={"broker": "fyers"})


@router.delete("/fyers", status_code=status.HTTP_204_NO_CONTENT)
def remove_fyers(me: Principal = Depends(current_user), session: Session = Depends(get_session),
                 runtime: Runtime = Depends(get_runtime)) -> None:
    try:
        removed = fyers.remove(session, me.workspace_id, runtime.http)
    except fyers.FyersNotConnected as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    audit(session, workspace_id=me.workspace_id, actor_type=ActorType.USER, actor_id=me.user_id,
          action="broker.removed", details={"broker": "fyers"})
    if removed:
        session.commit()
        runtime.forget_broker(removed)
        runtime.hub.retarget(me.workspace_id, PAPER)


@router.post("/mode")
def switch_mode(body: ModeIn, me: Principal = Depends(current_user), session: Session = Depends(get_session),
                runtime: Runtime = Depends(get_runtime)) -> ModeOut:
    """Switch the workspace between paper and live. Going live needs the word LIVE typed in,
    so it can't happen by a stray click; going back to paper never needs anything."""
    if body.mode == ExecutionMode.LIVE and body.confirm != "LIVE":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Type LIVE to confirm switching to live")
    try:
        conn = fyers.set_mode(session, me.workspace_id, body.mode)
    except fyers.FyersNotConnected as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    audit(session, workspace_id=me.workspace_id, actor_type=ActorType.USER, actor_id=me.user_id,
          action="broker.mode_changed", details={"mode": body.mode.value, "connection_id": conn.id})
    record_event(session, event_type="broker.mode_changed", workspace_id=me.workspace_id,
                 correlation_id=new_id("corr"), source="brokers", payload={"mode": body.mode.value})
    session.commit()
    runtime.hub.retarget(me.workspace_id, conn.id if body.mode == ExecutionMode.LIVE else PAPER)
    return ModeOut(mode=body.mode, connection_id=conn.id)


@router.get("/fyers/account")
def fyers_account(me: Principal = Depends(current_user), session: Session = Depends(get_session),
                  runtime: Runtime = Depends(get_runtime)) -> FyersAccountOut:
    try:
        return FyersAccountOut.model_validate(fyers.account(session, me.workspace_id, runtime.http))
    except fyers.FyersNotConnected as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    except FyersSessionExpired:
        session.commit()  # remember the token is dead, then tell the page to offer a fresh login
        raise HTTPException(status.HTTP_409_CONFLICT, "Your FYERS login has expired. Log in again.") from None
    except FyersError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from None
