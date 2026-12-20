"""Request dependencies: the runtime, a DB session and the authenticated user."""

from collections.abc import Iterator
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.auth.security import hash_token
from backend.core.database import utcnow
from backend.core.models import AuthSession, User
from backend.core.runtime import Runtime

SESSION_COOKIE = "klynt_session"
_bearer = HTTPBearer(auto_error=False)


def get_runtime(request: Request) -> Runtime:
    return request.app.state.runtime


def get_session(runtime: Runtime = Depends(get_runtime)) -> Iterator[Session]:
    session = runtime.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@dataclass(frozen=True)
class Principal:
    user_id: str
    workspace_id: str
    email: str
    is_admin: bool
    session_id: str


def current_user(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: Session = Depends(get_session),
) -> Principal:
    token = creds.credentials if creds else request.cookies.get(SESSION_COOKIE)
    unauthorized = HTTPException(
        status.HTTP_401_UNAUTHORIZED, "Not authenticated", headers={"WWW-Authenticate": "Bearer"}
    )
    principal = principal_for_token(session, token)
    if principal is None:
        raise unauthorized
    return principal


def principal_for_token(session: Session, token: str | None) -> Principal | None:
    """The signed-in user for a session token, or None if it's missing, revoked or expired.
    Shared by HTTP requests and the WebSocket stream."""
    if not token:
        return None
    row = session.query(AuthSession).filter_by(token_hash=hash_token(token)).first()
    if row is None or row.revoked_at is not None or row.expires_at <= utcnow():
        return None
    user = session.get(User, row.user_id)
    if user is None:
        return None
    return Principal(user.id, user.workspace_id, user.email, user.is_admin, row.id)
