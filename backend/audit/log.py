"""Tamper-evident audit log (PRD 18, SEC-14).

Each event stores sha256(prev_hash + canonical event JSON). Editing or deleting any row breaks
the chain, which `verify_chain` detects. Secrets must never be passed in `details`.
"""

import hashlib
import json
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.database import utcnow
from backend.core.domain import ActorType, new_id
from backend.core.models import AuditEvent

GENESIS = "0" * 64
_REDACT_KEYS = {"password", "api_key", "secret", "token", "credentials", "access_token"}


def _jsonable(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, dict):
        return {
            k: ("[REDACTED]" if k.lower() in _REDACT_KEYS else _jsonable(v)) for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [_jsonable(v) for v in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def _digest(prev_hash: str, event: AuditEvent) -> str:
    body = json.dumps(
        {
            "id": event.id,
            "workspace_id": event.workspace_id,
            "occurred_at": event.occurred_at.isoformat(),
            "actor_type": event.actor_type,
            "actor_id": event.actor_id,
            "action": event.action,
            "correlation_id": event.correlation_id,
            "details": event.details,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256((prev_hash + body).encode()).hexdigest()


def audit(
    session: Session,
    *,
    workspace_id: str,
    actor_type: ActorType,
    actor_id: str | None,
    action: str,
    details: dict | None = None,
    correlation_id: str | None = None,
) -> AuditEvent:
    last = session.scalars(select(AuditEvent).order_by(AuditEvent.seq.desc()).limit(1)).first()
    prev_hash = last.hash if last else GENESIS
    event = AuditEvent(
        id=new_id("aud"),
        workspace_id=workspace_id,
        occurred_at=utcnow(),
        actor_type=str(actor_type),
        actor_id=actor_id,
        action=action,
        correlation_id=correlation_id,
        details=_jsonable(details or {}),
        prev_hash=prev_hash,
    )
    event.hash = _digest(prev_hash, event)
    session.add(event)
    session.flush()
    return event


def verify_chain(session: Session) -> tuple[bool, int | None]:
    """Returns (ok, first_bad_seq)."""
    prev = GENESIS
    for event in session.scalars(select(AuditEvent).order_by(AuditEvent.seq)):
        if event.prev_hash != prev or _digest(prev, event) != event.hash:
            return False, event.seq
        prev = event.hash
    return True, None
