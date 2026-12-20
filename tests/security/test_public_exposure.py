"""Protections needed once Klynt is reachable from the internet."""

from pydantic import SecretStr

from backend.core.config import settings

SETUP = {"email": "admin@example.com", "password": "correct-horse-battery"}


def test_setup_requires_token_when_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "klynt_setup_token", SecretStr("s3cret-setup-token"))
    assert client.post("/api/v1/setup", json=SETUP).status_code == 403
    assert client.post("/api/v1/setup", json={**SETUP, "setup_token": "wrong"}).status_code == 403
    assert client.post("/api/v1/setup", json={**SETUP, "setup_token": "s3cret-setup-token"}).status_code == 201


def test_repeated_failed_logins_are_throttled(authed):
    authed.headers.pop("Authorization")
    bad = {"email": "admin@example.com", "password": "not-the-password"}
    for _ in range(5):
        assert authed.post("/api/v1/auth/login", json=bad).status_code == 401
    # Even the correct password is refused while throttled.
    blocked = authed.post("/api/v1/auth/login", json=SETUP)
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0


def test_unknown_emails_are_throttled_too(client):
    for i in range(5):
        client.post("/api/v1/auth/login", json={"email": f"user{i}@example.com", "password": "guess-guess"})
    r = client.post("/api/v1/auth/login", json={"email": "someone@example.com", "password": "guess-guess"})
    assert r.status_code == 429  # same source address
