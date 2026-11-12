import secrets
from datetime import UTC, datetime, timedelta

from fastapi import Cookie, Header, HTTPException, Request, Response, status

from ..config import get_settings

_sessions: dict[str, tuple[datetime, str]] = {}


def authenticate_admin(token: str | None) -> None:
    expected = get_settings().admin_token
    if not expected:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="autenticação administrativa não configurada")
    if not token or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="credencial administrativa inválida")


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    """Compatibilidade para testes e integrações internas legadas."""
    authenticate_admin(x_admin_token)


def create_session() -> tuple[str, str]:
    session_id = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    _sessions[session_id] = (datetime.now(UTC) + timedelta(seconds=get_settings().session_ttl_seconds), csrf_token)
    return session_id, csrf_token


def revoke_session(session_id: str | None) -> None:
    if session_id:
        _sessions.pop(session_id, None)


def require_session(
    request: Request,
    session_id: str | None = Cookie(default=None, alias="ccav_session"),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> None:
    record = _sessions.get(session_id or "")
    if record is None or record[0] <= datetime.now(UTC):
        revoke_session(session_id)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="sessão administrativa inválida")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and (not csrf_token or not secrets.compare_digest(csrf_token, record[1])):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="token CSRF inválido")


def set_session_cookies(response: Response, session_id: str, csrf_token: str) -> None:
    secure = get_settings().session_cookie_secure
    response.set_cookie("ccav_session", session_id, httponly=True, secure=secure, samesite="lax", max_age=get_settings().session_ttl_seconds, path="/")
    response.set_cookie("ccav_csrf", csrf_token, httponly=False, secure=secure, samesite="lax", max_age=get_settings().session_ttl_seconds, path="/")

