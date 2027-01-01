import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock

from fastapi import Cookie, Depends, Header, HTTPException, Request, Response, status

from ..config import get_settings


@dataclass(frozen=True)
class SessionContext:
    user_id: str | None
    username: str | None
    name: str | None
    role: str
    must_change_password: bool = False


@dataclass(frozen=True)
class SessionRecord:
    expires_at: datetime
    csrf_token: str
    context: SessionContext


_sessions: dict[str, SessionRecord] = {}
_login_attempts: dict[str, list[datetime]] = {}
_auth_lock = Lock()
_MAX_LOGIN_ATTEMPTS = 5
_LOGIN_WINDOW = timedelta(minutes=15)
_CLEANUP_ATTEMPTS: dict[str, list[datetime]] = {}
_MAX_CLEANUP_ATTEMPTS = 3
_CLEANUP_WINDOW = timedelta(minutes=15)


def authenticate_admin(token: str | None) -> None:
    expected = get_settings().admin_token
    if not expected:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="autenticação administrativa não configurada")
    if not token or not secrets.compare_digest(token, expected):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="credencial administrativa inválida")


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    """Compatibilidade para testes e integrações internas legadas."""
    authenticate_admin(x_admin_token)


def create_session(context: SessionContext | None = None) -> tuple[str, str]:
    session_id = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    if context is None:
        context = SessionContext(user_id=None, username=None, name=None, role="ADMINISTRADOR")
    record = SessionRecord(datetime.now(UTC) + timedelta(seconds=get_settings().session_ttl_seconds), csrf_token, context)
    with _auth_lock:
        _sessions[session_id] = record
    return session_id, csrf_token


def revoke_session(session_id: str | None) -> None:
    if session_id:
        with _auth_lock:
            _sessions.pop(session_id, None)


def revoke_user_sessions(user_id: str) -> None:
    with _auth_lock:
        for session_id, record in list(_sessions.items()):
            if record.context.user_id == user_id:
                _sessions.pop(session_id, None)


def require_session(
    request: Request,
    session_id: str | None = Cookie(default=None, alias="ccav_session"),
    campaign_session_id: str | None = Cookie(default=None, alias="ccav_campaign_session"),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> SessionContext:
    campaign_scope = request.headers.get("X-CCAV-Session-Scope") == "campaigns" or request.query_params.get("scope") == "campaigns"
    session_id = campaign_session_id if campaign_scope else session_id
    with _auth_lock:
        record = _sessions.get(session_id or "")
    if record is None or record.expires_at <= datetime.now(UTC):
        revoke_session(session_id)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="sessão administrativa inválida")
    if record.context.must_change_password and request.url.path not in {"/auth/me", "/auth/trocar-senha", "/auth/logout"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="altere a senha temporária para continuar")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and (not csrf_token or not secrets.compare_digest(csrf_token, record.csrf_token)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="token CSRF inválido")
    return record.context


def require_campaign_session(
    request: Request,
    session_id: str | None = Cookie(default=None, alias="ccav_campaign_session"),
    csrf_token: str | None = Header(default=None, alias="X-CSRF-Token"),
) -> SessionContext:
    with _auth_lock:
        record = _sessions.get(session_id or "")
    if record is None or record.expires_at <= datetime.now(UTC):
        revoke_session(session_id)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="sessão de campanhas inválida")
    if record.context.must_change_password and request.url.path not in {"/auth/campaigns/me", "/auth/campaigns/logout", "/auth/trocar-senha"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="altere a senha temporária para continuar")
    if request.method not in {"GET", "HEAD", "OPTIONS"} and (not csrf_token or not secrets.compare_digest(csrf_token, record.csrf_token)):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="token CSRF inválido")
    return record.context


def require_role(*roles: str):
    def dependency(context: SessionContext = Depends(require_session)) -> SessionContext:
        if context.role not in roles:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="usuário sem permissão")
        return context

    return dependency


def login_key(request: Request, username: str) -> str:
    address = request.client.host if request.client else "desconhecido"
    return f"{address}:{username.casefold()}"


def enforce_login_limit(key: str) -> None:
    now = datetime.now(UTC)
    with _auth_lock:
        recent = [attempt for attempt in _login_attempts.get(key, []) if now - attempt < _LOGIN_WINDOW]
        _login_attempts[key] = recent
    if len(recent) >= _MAX_LOGIN_ATTEMPTS:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="muitas tentativas; aguarde antes de tentar novamente")


def record_login_failure(key: str) -> None:
    with _auth_lock:
        _login_attempts.setdefault(key, []).append(datetime.now(UTC))


def clear_login_failures(key: str) -> None:
    with _auth_lock:
        _login_attempts.pop(key, None)


def cleanup_key(request: Request, user_id: str) -> str:
    address = request.client.host if request.client else "desconhecido"
    return f"{address}:{user_id}"


def enforce_cleanup_limit(key: str) -> None:
    now = datetime.now(UTC)
    with _auth_lock:
        recent = [attempt for attempt in _CLEANUP_ATTEMPTS.get(key, []) if now - attempt < _CLEANUP_WINDOW]
        _CLEANUP_ATTEMPTS[key] = recent
    if len(recent) >= _MAX_CLEANUP_ATTEMPTS:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="muitas tentativas de limpeza; aguarde antes de tentar novamente")


def record_cleanup_failure(key: str) -> None:
    with _auth_lock:
        _CLEANUP_ATTEMPTS.setdefault(key, []).append(datetime.now(UTC))


def clear_cleanup_failures(key: str) -> None:
    with _auth_lock:
        _CLEANUP_ATTEMPTS.pop(key, None)


def set_session_cookies(response: Response, session_id: str, csrf_token: str) -> None:
    secure = get_settings().session_cookie_secure
    response.set_cookie("ccav_session", session_id, httponly=True, secure=secure, samesite="lax", max_age=get_settings().session_ttl_seconds, path="/")
    response.set_cookie("ccav_csrf", csrf_token, httponly=False, secure=secure, samesite="lax", max_age=get_settings().session_ttl_seconds, path="/")


def set_campaign_session_cookies(response: Response, session_id: str, csrf_token: str) -> None:
    secure = get_settings().session_cookie_secure
    ttl = get_settings().session_ttl_seconds
    response.set_cookie("ccav_campaign_session", session_id, httponly=True, secure=secure, samesite="lax", max_age=ttl, path="/")
    response.set_cookie("ccav_campaign_csrf", csrf_token, httponly=False, secure=secure, samesite="lax", max_age=ttl, path="/")
