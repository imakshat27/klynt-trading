"""A small client for the FYERS API v3 (https://fyers.in/api-docs/v3/).

Only what Klynt uses: the daily login (authorization code -> access token) and the read-only
account endpoints. Every call goes through a rate limiter, because FYERS blocks an account
from the API for the rest of the day if it exceeds the per-minute limit more than 3 times.

FYERS rules this module follows (see docs/brokers/fyers.md):
- Requests carry `Authorization: <app_id>:<access_token>`.
- Access tokens expire every day at 06:30 IST; expired tokens return codes -8/-15/-16/-17.
- appIdHash is SHA-256 of "<app_id>:<app_secret>". The secret itself never leaves the server.
"""

from __future__ import annotations

import hashlib
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx

API = "https://api-t1.fyers.in/api/v3"
DATA = "https://api-t1.fyers.in/data"
QUOTES_PER_REQUEST = 50  # Standard plan
IST = timezone(timedelta(hours=5, minutes=30))
TOKEN_EXPIRED_CODES = {-8, -15, -16, -17}
REQUEST_TIMEOUT = httpx.Timeout(10, connect=5)
# FYERS' funds endpoint can take well over 10 s to answer (its own SDK sets no timeout at all).
SLOW_TIMEOUT = httpx.Timeout(30, connect=5)


class FyersError(Exception):
    def __init__(self, message: str, code: int | None = None) -> None:
        super().__init__(message)
        self.code = code


class FyersUnknownOutcome(FyersError):
    """An order request may or may not have reached FYERS (a timeout, or FYERS' "not acknowledged"
    reply). Never resend: look the order up instead."""


class FyersSessionExpired(FyersError):
    """The daily access token has expired or was revoked: the user must log in again."""


def app_id_hash(app_id: str, secret: str) -> str:
    return hashlib.sha256(f"{app_id}:{secret}".encode()).hexdigest()


def token_expiry(issued_at: datetime) -> datetime:
    """FYERS tokens die at the next 06:30 IST after they were issued."""
    local = issued_at.astimezone(IST)
    cutoff = local.replace(hour=6, minute=30, second=0, microsecond=0)
    if local >= cutoff:
        cutoff += timedelta(days=1)
    return cutoff.astimezone(UTC)


def authorize_url(app_id: str, redirect_uri: str, state: str) -> str:
    query = urlencode({"client_id": app_id, "redirect_uri": redirect_uri, "response_type": "code", "state": state})
    return f"{API}/generate-authcode?{query}"


class RateLimiter:
    """Sliding windows for per-second and per-minute caps. Blocks briefly for the per-second
    cap; refuses outright when the per-minute budget is spent, so we never trip FYERS' block."""

    def __init__(self, per_second: int, per_minute: int) -> None:
        self.per_second, self.per_minute = per_second, per_minute
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            now = time.monotonic()
            while self._calls and now - self._calls[0] > 60:
                self._calls.popleft()
            if len(self._calls) >= self.per_minute:
                raise FyersError("Klynt paused FYERS requests to stay inside the rate limit. Try again in a minute.", -429)
            recent = [t for t in self._calls if now - t < 1]
            if len(recent) >= self.per_second:
                time.sleep(max(0.0, 1 - (now - recent[0])))
            self._calls.append(time.monotonic())


# Standard plan: transaction + user-info APIs allow 10/s and 200/min. We stay well below both.
ACCOUNT_LIMITER = RateLimiter(per_second=5, per_minute=120)
# Data APIs (quotes, history) allow 5/s and 50/min. The daily allowance is handled by DataBudget.
DATA_LIMITER = RateLimiter(per_second=4, per_minute=40)


@dataclass(frozen=True)
class FyersClient:
    app_id: str
    access_token: str
    http: httpx.Client
    limiter: RateLimiter = ACCOUNT_LIMITER

    def _headers(self) -> dict[str, str]:
        # The same headers FYERS' official SDK sends.
        return {"Authorization": f"{self.app_id}:{self.access_token}", "Content-Type": "application/json", "version": "3"}

    def _get(self, path: str, timeout: httpx.Timeout = REQUEST_TIMEOUT, attempts: int = 2) -> dict:
        """GET, retried once by default. Reads are safe to repeat; a common cause of a timeout is a
        pooled connection the network dropped while idle, and the retry gets a fresh one."""
        last: httpx.HTTPError | None = None
        for _ in range(attempts):
            self.limiter.acquire()
            try:
                return _parse(self.http.get(f"{API}{path}", headers=self._headers(), timeout=timeout))
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last = exc
        raise FyersError(f"FYERS didn't answer {path.strip('/')} in time ({last.__class__.__name__})") from last

    def profile(self) -> dict:
        return self._get("/profile").get("data", {})

    def funds(self) -> list[dict]:
        # Slow, not flaky: one long wait beats two short ones.
        return self._get("/funds", timeout=SLOW_TIMEOUT, attempts=1).get("fund_limit", [])

    def holdings(self) -> dict:
        body = self._get("/holdings")
        return {"overall": body.get("overall", {}), "holdings": body.get("holdings", [])}

    def positions(self) -> dict:
        body = self._get("/positions")
        return {"overall": body.get("overall", {}), "positions": body.get("netPositions", [])}

    def orders(self) -> list[dict]:
        """Today's order book, across every FYERS platform (web, app and API)."""
        return self._get("/orders").get("orderBook", [])

    def order(self, order_id: str) -> dict | None:
        rows = self._get(f"/orders?id={order_id}").get("orderBook", [])
        return rows[0] if rows else None

    # --- orders: one attempt each, never retried --------------------------------------------

    def _write(self, method: str, body: dict) -> dict:
        """Send an order request exactly once. A retried order can be placed twice, so a timeout
        is reported as an unknown outcome for the caller to look up."""
        self.limiter.acquire()  # raises before anything is sent if Klynt is at its own limit
        try:
            r = self.http.request(method, f"{API}/orders/sync", json=body, headers=self._headers(),
                                  timeout=REQUEST_TIMEOUT)
        except httpx.HTTPError as exc:
            raise FyersUnknownOutcome(f"FYERS didn't confirm the order in time ({exc.__class__.__name__})") from exc
        if r.status_code == 429:
            raise FyersError("FYERS is rate-limiting orders. Wait a moment and try again.", -429)
        parsed = _parse(r)
        if parsed.get("code") == 201 or r.status_code == 202:  # FYERS: "request made, not acknowledged"
            raise FyersUnknownOutcome(str(parsed.get("message") or "FYERS hasn't acknowledged the order yet"))
        return parsed

    def place_order(self, body: dict) -> str:
        return str(self._write("POST", body)["id"])

    def modify_order(self, body: dict) -> str:
        return str(self._write("PATCH", body).get("id") or body["id"])

    def cancel_order(self, order_id: str) -> str:
        return str(self._write("DELETE", {"id": order_id}).get("id") or order_id)

    def trades(self) -> list[dict]:
        return self._get("/tradebook").get("tradeBook", [])

    # --- market data (counted against the daily data allowance by the caller) ------------

    def _get_data(self, path: str, params: dict) -> dict:
        DATA_LIMITER.acquire()
        try:
            r = self.http.get(f"{DATA}{path}", params=params, headers=self._headers(), timeout=REQUEST_TIMEOUT)
        except httpx.HTTPError as exc:
            raise FyersError(f"FYERS didn't answer {path.strip('/')} in time ({exc.__class__.__name__})") from exc
        return _parse(r)

    def quotes(self, fyers_symbols: list[str]) -> list[dict]:
        """Latest quotes, at most 50 symbols per call. Each entry is {n, s, v}."""
        if len(fyers_symbols) > QUOTES_PER_REQUEST:
            raise ValueError(f"At most {QUOTES_PER_REQUEST} symbols per quotes request")
        return self._get_data("/quotes", {"symbols": ",".join(fyers_symbols)}).get("d", [])

    def history(self, fyers_symbol: str, resolution: str, range_from: int, range_to: int) -> list[list]:
        """Candles as [epoch, open, high, low, close, volume]."""
        body = self._get_data("/history", {"symbol": fyers_symbol, "resolution": resolution, "date_format": "0",
                                           "range_from": str(range_from), "range_to": str(range_to),
                                           "cont_flag": "1"})
        return body.get("candles", [])

    def logout(self) -> None:
        self.limiter.acquire()
        try:
            self.http.post(f"{API}/logout", headers=self._headers(), timeout=REQUEST_TIMEOUT)
        except httpx.HTTPError:
            pass  # best effort: the token is dropped locally either way


def exchange_auth_code(http: httpx.Client, app_id: str, secret: str, auth_code: str) -> str:
    """Trade the one-time code from the login redirect for the day's access token."""
    ACCOUNT_LIMITER.acquire()
    try:
        r = http.post(
            f"{API}/validate-authcode",
            json={"grant_type": "authorization_code", "appIdHash": app_id_hash(app_id, secret), "code": auth_code},
            headers={"version": "3"},
            timeout=REQUEST_TIMEOUT,
        )
    except httpx.HTTPError as exc:
        raise FyersError(f"Couldn't reach FYERS: {exc.__class__.__name__}") from exc
    token = _parse(r).get("access_token")
    if not token:
        raise FyersError("FYERS didn't return an access token")
    return token


def _parse(r: httpx.Response) -> dict:
    try:
        body = r.json()
    except ValueError:
        raise FyersError(f"FYERS returned an unreadable response (HTTP {r.status_code})") from None
    if not isinstance(body, dict):
        raise FyersError("FYERS returned an unexpected response")
    code = body.get("code")
    # Most replies carry s="ok"; the documented quotes and history samples omit it.
    succeeded = body.get("s") == "ok" or ("s" not in body and code in (None, 200))
    if succeeded and r.status_code < 400:
        return body
    message = str(body.get("message") or f"FYERS error (HTTP {r.status_code})")
    if code in TOKEN_EXPIRED_CODES or r.status_code == 401:
        raise FyersSessionExpired(message, code)
    raise FyersError(message, code)
