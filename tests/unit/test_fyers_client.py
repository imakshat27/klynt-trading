"""Pure pieces of the FYERS client: token expiry, the login URL and the rate limiter."""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import pytest

from backend.brokers.fyers.client import (
    FyersError,
    RateLimiter,
    app_id_hash,
    authorize_url,
    token_expiry,
)
from backend.brokers.fyers.service import _split_symbol


def test_token_expires_at_the_next_0630_ist():
    # 10:00 IST on 21 Dec -> 06:30 IST on 22 Dec (01:00 UTC)
    assert token_expiry(datetime(2026, 12, 21, 4, 30, tzinfo=UTC)) == datetime(2026, 12, 22, 1, 0, tzinfo=UTC)
    # 05:00 IST (before the cutoff) -> 06:30 IST the same morning
    assert token_expiry(datetime(2026, 12, 20, 23, 30, tzinfo=UTC)) == datetime(2026, 12, 21, 1, 0, tzinfo=UTC)


def test_app_id_hash_matches_the_documented_recipe():
    import hashlib

    assert app_id_hash("A-200", "x") == hashlib.sha256(b"A-200:x").hexdigest()


def test_authorize_url_carries_state_and_redirect():
    q = parse_qs(urlparse(authorize_url("A-200", "https://k.example/cb", "st")).query)
    assert q == {"client_id": ["A-200"], "redirect_uri": ["https://k.example/cb"], "response_type": ["code"], "state": ["st"]}


def test_rate_limiter_refuses_past_the_minute_budget():
    limiter = RateLimiter(per_second=100, per_minute=3)
    for _ in range(3):
        limiter.acquire()
    with pytest.raises(FyersError):
        limiter.acquire()


@pytest.mark.parametrize(("raw", "want"), [("NSE:SBIN-EQ", ("SBIN", "NSE")), ("BSE:TCS-BE", ("TCS", "BSE")),
                                          ("MCX:SILVERMIC20AUGFUT", ("SILVERMIC20AUGFUT", "MCX"))])
def test_split_symbol(raw, want):
    assert _split_symbol(raw) == want
