from sqlalchemy import update

from backend.audit.log import audit, verify_chain
from backend.core.database import session_scope
from backend.core.domain import ActorType
from backend.core.models import AuditEvent
from backend.events.outbox import publish_pending, record_event


def _write(sf, n=3):
    with session_scope(sf) as s:
        for i in range(n):
            audit(s, workspace_id="ws", actor_type=ActorType.USER, actor_id="u", action=f"a{i}", details={"i": i})


def test_chain_verifies_and_detects_tampering(session_factory):
    _write(session_factory)
    with session_scope(session_factory) as s:
        assert verify_chain(s) == (True, None)
        s.execute(update(AuditEvent).where(AuditEvent.seq == 2).values(details={"i": 999}))
    with session_scope(session_factory) as s:
        assert verify_chain(s) == (False, 2)


def test_chain_detects_deletion(session_factory):
    _write(session_factory)
    with session_scope(session_factory) as s:
        s.delete(s.get(AuditEvent, 2))
    with session_scope(session_factory) as s:
        assert verify_chain(s)[0] is False


def test_secrets_are_redacted(session_factory):
    with session_scope(session_factory) as s:
        e = audit(s, workspace_id="ws", actor_type=ActorType.SYSTEM, actor_id=None, action="x",
                  details={"api_key": "sk-123", "nested": {"password": "p"}, "ok": 1})
        assert e.details == {"api_key": "[REDACTED]", "nested": {"password": "[REDACTED]"}, "ok": 1}


def test_outbox_publishes_in_order_and_retries_after_failure(session_factory):
    with session_scope(session_factory) as s:
        for i in range(3):
            record_event(s, event_type=f"t{i}", workspace_id="ws", correlation_id="c", source="test", payload={})
    seen = []

    def flaky(env):
        if env["event_type"] == "t1" and "t1" not in [x for x in seen if x == "fail"]:
            seen.append("fail")
            raise RuntimeError("delivery failed")
        seen.append(env["event_type"])

    with session_scope(session_factory) as s:
        assert publish_pending(s, flaky) == 1  # stops at the failure to preserve order
    with session_scope(session_factory) as s:
        assert publish_pending(s, seen.append) == 2
    assert [x if isinstance(x, str) else x["event_type"] for x in seen] == ["t0", "fail", "t1", "t2"]
