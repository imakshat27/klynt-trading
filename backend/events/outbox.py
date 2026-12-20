"""Durable event publication via a transactional outbox.

Producers call `record_event` inside the same DB transaction as the state change. A relay
(`publish_pending`) later delivers unpublished rows to subscribers (Redis Streams, WebSockets,
notification workers) and marks them published. Consumers must be idempotent on `event_id`.
"""

from collections.abc import Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.database import utcnow
from backend.core.models import OutboxEvent


def record_event(
    session: Session,
    *,
    event_type: str,
    workspace_id: str,
    correlation_id: str,
    source: str,
    payload: dict,
    schema_version: int = 1,
) -> OutboxEvent:
    event = OutboxEvent(
        event_type=event_type,
        schema_version=schema_version,
        workspace_id=workspace_id,
        correlation_id=correlation_id,
        source=source,
        payload=payload,
    )
    session.add(event)
    return event


def envelope(event: OutboxEvent) -> dict:
    """The PRD 21.3 event envelope."""
    return {
        "event_id": event.id,
        "event_type": event.event_type,
        "schema_version": event.schema_version,
        "workspace_id": event.workspace_id,
        "correlation_id": event.correlation_id,
        "timestamp": _iso(event.created_at),
        "source": event.source,
        "payload": event.payload,
    }


def publish_pending(
    session: Session, deliver: Callable[[dict], None], *, limit: int = 500
) -> int:
    """Deliver unpublished events in creation order. Stops at the first delivery failure so
    ordering is preserved; the failed event is retried on the next run."""
    events = session.scalars(
        select(OutboxEvent)
        .where(OutboxEvent.published_at.is_(None))
        .order_by(OutboxEvent.created_at, OutboxEvent.id)
        .limit(limit)
    ).all()
    delivered = 0
    for event in events:
        try:
            deliver(envelope(event))
        except Exception:
            break
        event.published_at = utcnow()
        delivered += 1
    session.flush()
    return delivered


def _iso(value: datetime) -> str:
    return value.isoformat().replace("+00:00", "Z")
