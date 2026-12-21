"""Klynt's FYERS connection: encrypted credentials, the daily login and a read-only account view.

Everything secret (App Secret, today's access token) lives in BrokerConnection.encrypted_credentials,
encrypted with KLYNT_SECRET_KEY. Nothing here can place an order: the connection is never the
workspace default, and Runtime.broker() refuses live adapters until live trading is built and
deliberately enabled.

FYERS' API terms (clause 11) forbid using its market data for paper or virtual trading, so this
data is shown only as your real FYERS account; paper trading keeps using simulated prices.
"""

from __future__ import annotations

import hashlib
import logging
import re
import secrets
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

import httpx
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from backend.brokers.fyers.client import (
    FyersClient,
    FyersError,
    FyersSessionExpired,
    exchange_auth_code,
    token_expiry,
)
from backend.core.crypto import decrypt_json, encrypt_json
from backend.core.database import utcnow
from backend.core.domain import ExecutionMode
from backend.core.models import BrokerApiUsage, BrokerConnection, DailyEquity, Order

BROKER = "fyers"
APP_ID_RE = re.compile(r"^[A-Z0-9]{6,20}-\d{3}$")
LOGIN_WINDOW = timedelta(minutes=10)
SNAPSHOT_TTL_SECONDS = 5

logger = logging.getLogger(__name__)

NOT_CONFIGURED, NEEDS_LOGIN, CONNECTED, EXPIRED = "not_configured", "needs_login", "connected", "expired"


class FyersNotConnected(Exception):
    pass


def _hash_state(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def get_connection(session: Session, workspace_id: str) -> BrokerConnection | None:
    return session.scalars(
        select(BrokerConnection).where(BrokerConnection.workspace_id == workspace_id, BrokerConnection.broker == BROKER)
    ).first()


def read(conn: BrokerConnection) -> dict:
    return decrypt_json(conn.encrypted_credentials) if conn.encrypted_credentials else {}


def _write(conn: BrokerConnection, creds: dict) -> None:
    conn.encrypted_credentials = encrypt_json(creds)


def status(conn: BrokerConnection | None, now: datetime | None = None) -> dict:
    """What the Brokers page shows. Never includes the secret or the token."""
    if conn is None:
        return {"broker": BROKER, "status": NOT_CONFIGURED}
    creds = read(conn)
    now = now or utcnow()
    expires = datetime.fromisoformat(creds["token_expires_at"]) if creds.get("token_expires_at") else None
    if creds.get("access_token") and expires and expires > now and conn.status != EXPIRED:
        state = CONNECTED
    elif creds.get("access_token"):
        state = EXPIRED
    else:
        state = NEEDS_LOGIN
    return {
        "broker": BROKER,
        "status": state,
        "app_id": creds.get("app_id"),
        "connected_as": creds.get("connected_as") if state == CONNECTED else None,
        "token_expires_at": expires if state == CONNECTED else None,
    }


def save_credentials(session: Session, workspace_id: str, app_id: str, secret: str) -> BrokerConnection:
    app_id = app_id.strip().upper()
    if not APP_ID_RE.match(app_id):
        raise ValueError("That doesn't look like a FYERS App ID (it ends in -200, e.g. ABC123XYZ-200)")
    if len(secret.strip()) < 6:
        raise ValueError("Enter the Secret Key shown for your app in the FYERS API dashboard")
    conn = get_connection(session, workspace_id)
    if conn is None:
        conn = BrokerConnection(workspace_id=workspace_id, broker=BROKER, mode=ExecutionMode.LIVE.value,
                                label="FYERS", is_default=False, status=NEEDS_LOGIN)
        session.add(conn)
    # New credentials invalidate any token issued under the old ones.
    _write(conn, {"app_id": app_id, "secret": secret.strip()})
    conn.status = NEEDS_LOGIN
    session.flush()
    return conn


def start_login(session: Session, workspace_id: str) -> tuple[str, str]:
    """Returns (app_id, state). The state is a single-use random value FYERS hands back on the
    redirect; matching it proves the login was started here (it stops login CSRF)."""
    conn = get_connection(session, workspace_id)
    if conn is None:
        raise FyersNotConnected("Save your FYERS App ID and Secret Key first")
    creds = read(conn)
    state = secrets.token_urlsafe(24)
    creds["state_hash"] = _hash_state(state)
    creds["state_expires_at"] = (utcnow() + LOGIN_WINDOW).isoformat()
    _write(conn, creds)
    return creds["app_id"], state


def complete_login(session: Session, http: httpx.Client, state: str, auth_code: str) -> BrokerConnection:
    """Handle the redirect back from FYERS. The browser arrives without Klynt's session cookie
    (it's SameSite=Strict and this is a cross-site navigation), so the state is what ties the
    redirect to the login you started."""
    wanted = _hash_state(state)
    conn = None
    for candidate in session.scalars(select(BrokerConnection).where(BrokerConnection.broker == BROKER)):
        creds = read(candidate)
        if creds.get("state_hash") and secrets.compare_digest(creds["state_hash"], wanted):
            conn = candidate
            break
    if conn is None:
        raise FyersError("This login link isn't valid. Start again from Klynt's Brokers page.")
    creds = read(conn)
    creds.pop("state_hash", None)
    expires_at = creds.pop("state_expires_at", None)
    _write(conn, creds)  # single use, even if what follows fails
    if not expires_at or datetime.fromisoformat(expires_at) < utcnow():
        raise FyersError("This login took longer than 10 minutes. Start again from Klynt's Brokers page.")

    token = exchange_auth_code(http, creds["app_id"], creds["secret"], auth_code)
    issued = utcnow()
    creds.update(access_token=token, token_issued_at=issued.isoformat(), token_expires_at=token_expiry(issued).isoformat())
    try:
        profile = FyersClient(creds["app_id"], token, http).profile()
        # Keep only a display name. The profile also carries PAN, phone and email; Klynt doesn't store those.
        creds["connected_as"] = profile.get("name") or profile.get("display_name")
    except FyersError:
        creds["connected_as"] = None
    _write(conn, creds)
    conn.status = CONNECTED
    _ACCOUNTS.pop(conn.id, None)
    return conn


def disconnect(session: Session, workspace_id: str, http: httpx.Client) -> None:
    conn = get_connection(session, workspace_id)
    if conn is None:
        return
    creds = read(conn)
    if creds.get("access_token"):
        FyersClient(creds["app_id"], creds["access_token"], http).logout()
    for key in ("access_token", "token_issued_at", "token_expires_at", "connected_as"):
        creds.pop(key, None)
    _write(conn, creds)
    conn.status = NEEDS_LOGIN
    _ACCOUNTS.pop(conn.id, None)


def set_mode(session: Session, workspace_id: str, mode: ExecutionMode) -> BrokerConnection:
    """Choose where orders and prices come from: paper (simulated) or live (FYERS).
    Exactly one connection is the workspace default."""
    paper = session.scalars(select(BrokerConnection).where(
        BrokerConnection.workspace_id == workspace_id, BrokerConnection.broker == "paper")).first()
    target = paper if mode == ExecutionMode.PAPER else get_connection(session, workspace_id)
    if target is None:
        raise FyersNotConnected("Connect FYERS first" if mode == ExecutionMode.LIVE else "No paper account")
    if mode == ExecutionMode.LIVE and status(target)["status"] != CONNECTED:
        raise FyersNotConnected("Log in to FYERS before switching to live")
    for conn in session.scalars(select(BrokerConnection).where(BrokerConnection.workspace_id == workspace_id)):
        conn.is_default = conn.id == target.id
    session.flush()
    return target


def remove(session: Session, workspace_id: str, http: httpx.Client) -> str | None:
    """Forget the FYERS connection. Returns its id, or None if there was none."""
    conn = get_connection(session, workspace_id)
    if conn is None:
        return None
    if session.scalars(select(Order.id).where(Order.connection_id == conn.id)).first():
        raise FyersNotConnected("FYERS has order history in Klynt, so it can't be removed. Log out instead.")
    if conn.is_default:  # never leave the workspace pointing at a connection that's gone
        set_mode(session, workspace_id, ExecutionMode.PAPER)
    disconnect(session, workspace_id, http)
    for model in (DailyEquity, BrokerApiUsage):
        session.execute(delete(model).where(model.connection_id == conn.id))
    session.delete(conn)
    return conn.id


# --- read-only account view -------------------------------------------------------------

# Each part of the account refreshes on its own, in the background, so one slow FYERS endpoint
# (funds can take well over 10 s) never holds up the others. The page gets whatever is ready and
# picks up the rest on its next refresh.
PARTS = ("funds", "holdings", "positions")
# How long a part stays fresh. Balances rarely change second to second, and funds is the slow one.
PART_TTL_SECONDS = {"funds": 30.0, "holdings": SNAPSHOT_TTL_SECONDS, "positions": SNAPSHOT_TTL_SECONDS}
FIRST_LOAD_WAIT_SECONDS = 8.0
_POOL = ThreadPoolExecutor(max_workers=6, thread_name_prefix="fyers")
_LOCK = threading.Lock()


@dataclass
class _Part:
    data: object = None
    fetched_at: float = 0.0
    error: str | None = None
    future: Future | None = None


@dataclass
class _AccountState:
    token: str
    parts: dict[str, _Part] = field(default_factory=lambda: {name: _Part() for name in PARTS})
    expired: bool = False


_ACCOUNTS: dict[str, _AccountState] = {}


def _refresh(state: _AccountState, name: str, fetch) -> None:
    try:
        data = fetch()
    except FyersSessionExpired:
        with _LOCK:
            state.expired = True
        return
    except FyersError as exc:
        with _LOCK:
            state.parts[name].error = str(exc)  # an older good value, if any, keeps showing
        return
    except Exception:
        logger.exception("FYERS %s refresh failed", name)
        with _LOCK:
            state.parts[name].error = "Klynt hit an unexpected error reading it"
        return
    with _LOCK:
        part = state.parts[name]
        part.data, part.fetched_at, part.error = data, time.monotonic(), None


def account(session: Session, workspace_id: str, http: httpx.Client) -> dict:
    """Funds, holdings and today's positions. Fresh parts are served from memory, so several open
    tabs cost FYERS one set of requests, not one each."""
    conn = get_connection(session, workspace_id)
    if conn is None or status(conn)["status"] != CONNECTED:
        raise FyersNotConnected("Log in to FYERS from the Brokers page first")
    creds = read(conn)
    client = FyersClient(creds["app_id"], creds["access_token"], http)
    fetchers = {"funds": client.funds, "holdings": client.holdings, "positions": client.positions}

    waiting: list[Future] = []
    with _LOCK:
        state = _ACCOUNTS.get(conn.id)
        if state is None or state.token != creds["access_token"]:  # first look, or a new login
            state = _ACCOUNTS[conn.id] = _AccountState(token=creds["access_token"])
        now = time.monotonic()
        for name, part in state.parts.items():
            running = part.future is not None and not part.future.done()
            stale = part.data is None or now - part.fetched_at > PART_TTL_SECONDS[name]
            if stale and not running:
                part.future = _POOL.submit(_refresh, state, name, fetchers[name])
                running = True
            if running and part.data is None:
                waiting.append(part.future)

    if waiting:  # first load: give FYERS a moment before answering with what's ready
        wait(waiting, timeout=FIRST_LOAD_WAIT_SECONDS)

    with _LOCK:
        if state.expired:
            _ACCOUNTS.pop(conn.id, None)
            conn.status = EXPIRED  # committed by the request's session
            raise FyersSessionExpired("Your FYERS login has expired")
        parts: dict = {}
        unavailable: dict[str, str] = {}
        for name, part in state.parts.items():
            if part.data is not None:
                parts[name] = part.data
            else:
                unavailable[name] = part.error or "FYERS is taking a while to answer"
    failed = [state.parts[n].error for n in PARTS if n in unavailable and state.parts[n].error]
    if len(failed) == len(PARTS):
        raise FyersError(failed[0])
    snapshot = _normalise(parts.get("funds"), parts.get("holdings"), parts.get("positions"))
    snapshot["unavailable"] = unavailable
    return snapshot


def _d(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _split_symbol(fyers_symbol: str) -> tuple[str, str]:
    """"NSE:SBIN-EQ" -> ("SBIN", "NSE")."""
    exchange, _, rest = fyers_symbol.partition(":")
    symbol = rest.rsplit("-", 1)[0] if rest.endswith(("-EQ", "-BE")) else rest
    return symbol or fyers_symbol, exchange


def _normalise(funds: list[dict] | None, holdings: dict | None, positions: dict | None) -> dict:
    """Missing parts (None) come back empty; the caller lists them under "unavailable"."""
    holdings = holdings or {"overall": {}, "holdings": []}
    positions = positions or {"overall": {}, "positions": []}
    by_title = {row.get("title"): row for row in funds or []}

    def fund(title: str) -> Decimal:
        return _d(by_title.get(title, {}).get("equityAmount"))

    held = []
    for h in holdings["holdings"]:
        symbol, exchange = _split_symbol(h.get("symbol", ""))
        held.append({
            "symbol": symbol, "exchange": exchange, "quantity": _d(h.get("remainingQuantity", h.get("quantity"))),
            "start_quantity": _d(h.get("quantity")),  # held at the start of the day
            "average_price": _d(h.get("costPrice")), "last_price": _d(h.get("ltp")),
            "market_value": _d(h.get("marketVal")), "pnl": _d(h.get("pl")),
        })
    open_positions = []
    for p in positions["positions"]:
        symbol, exchange = _split_symbol(p.get("symbol", ""))
        open_positions.append({
            "symbol": symbol, "exchange": exchange, "product": p.get("productType"), "quantity": _d(p.get("netQty")),
            "average_price": _d(p.get("netAvg", p.get("avgPrice"))), "last_price": _d(p.get("ltp")),
            "realized_pnl": _d(p.get("realized_profit")), "unrealized_pnl": _d(p.get("unrealized_profit")),
            "pnl": _d(p.get("pl")),
        })
    overall = holdings["overall"]
    return {
        "funds": {
            "available": fund("Available Balance"), "utilized": fund("Utilized Amount"),
            "total": fund("Total Balance"), "realized_pnl": fund("Realized Profit and Loss"),
        } if funds is not None else None,
        "holdings": held,
        "holdings_value": _d(overall.get("total_current_value")),
        "holdings_invested": _d(overall.get("total_investment")),
        "holdings_pnl": _d(overall.get("total_pl")),
        "positions": open_positions,
        "positions_pnl": _d(positions["overall"].get("pl_total")),
        "fetched_at": utcnow(),
    }
