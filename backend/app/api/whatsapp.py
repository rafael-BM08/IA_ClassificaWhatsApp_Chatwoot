import hashlib
import hmac
import json
import secrets
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.session import get_session
from ..integrations.whatsapp import valid_signature
from ..repositories.whatsapp import WhatsAppRepository
from ..schemas.conversations import (
    MensagemRead,
    WhatsAppAuthorizationCreate,
    WhatsAppAuthorizationRead,
)
from ..services.whatsapp import (
    ChannelError,
    classify_next,
    enabled,
    first_contact,
    ingest,
    record_web_receipt,
    send_manual,
)
from .security import SessionContext, require_role

webhook_router = APIRouter(prefix="/webhooks/whatsapp", tags=["whatsapp"])
channel_router = APIRouter(prefix="/api/whatsapp", tags=["whatsapp"])


class ManualText(BaseModel):
    conversa_id: uuid.UUID
    chave: uuid.UUID
    conteudo: str = Field(min_length=1, max_length=4096, pattern=r"\S")
    confirmar: bool = False
    autorizacao_id: uuid.UUID | None = None


class FirstContact(BaseModel):
    mensagem_id: uuid.UUID
    confirmar: bool = False
    reenvio_unico: bool = False


@channel_router.post("/primeiro-contato", response_model=MensagemRead)
async def send_first_contact(payload: FirstContact, session: Session = Depends(get_session),
                             context: SessionContext = Depends(require_role("ADMINISTRADOR"))):
    try:
        return await first_contact(session, get_settings(), context, payload.mensagem_id, payload.confirmar,
                                   payload.reenvio_unico)
    except ChannelError as exc:
        session.rollback()
        raise handle_error(exc) from exc


@channel_router.get("/configuracao")
async def channel_configuration(
    context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")),
    session: Session = Depends(get_session),
) -> dict:
    s = get_settings()
    meta_ready = all(
        (
            s.whatsapp_access_token,
            s.whatsapp_app_secret,
            s.whatsapp_verify_token,
            s.whatsapp_phone_number_id,
            s.whatsapp_waba_id,
            s.whatsapp_graph_version,
        )
    )
    web_ready = bool(
        s.whatsapp_web_enabled
        and s.whatsapp_web_control_token
        and s.whatsapp_web_event_secret
    )
    connection_state = "desconectado"
    if s.whatsapp_provider == "WHATSAPP_WEB":
        from ..services.whatsapp_web_control import control_web_session

        connection = await control_web_session(s, "status")
        connection_state = str(connection.get("estado", "desconectado"))
    provider_ready = meta_ready if s.whatsapp_provider == "META" else web_ready
    repo = WhatsAppRepository(session)
    authorized_test_recipients = repo.authorized_test_recipient_count()
    individual_send_ready = bool(
        context.role == "ADMINISTRADOR"
        and s.whatsapp_provider == "WHATSAPP_WEB"
        and s.whatsapp_enabled
        and s.whatsapp_web_enabled
        and s.whatsapp_external_send_enabled
        and s.whatsapp_live_authorized
        and s.whatsapp_external_backup_verified
        and s.whatsapp_current_db_test_send_enabled
        and authorized_test_recipients >= 1
        and web_ready
    )
    if not individual_send_ready:
        if authorized_test_recipients == 0:
            individual_send_reason = "Cadastre um cliente e marque a autorização para mensagens de teste."
        else:
            individual_send_reason = "Feche a Central e reinicie pelo iniciador principal; confirme o envio individual e a custódia do backup."
    else:
        individual_send_reason = None
    return {
        "provedor": s.whatsapp_provider,
        "habilitado": s.whatsapp_enabled,
        "envio_externo_habilitado": bool(
            s.whatsapp_provider in ("META", "WHATSAPP_WEB")
            and s.whatsapp_enabled
            and s.whatsapp_external_send_enabled
            and s.whatsapp_live_authorized
            and s.whatsapp_external_backup_verified
            and provider_ready
        ),
        "campanhas_reais": bool(
            s.whatsapp_campaign_send_enabled
            and s.whatsapp_provider == "WHATSAPP_WEB"
            and s.whatsapp_enabled
            and s.whatsapp_web_enabled
            and s.whatsapp_external_send_enabled
            and s.whatsapp_live_authorized
            and s.whatsapp_external_backup_verified
            and s.whatsapp_current_db_test_send_enabled
            and web_ready
            and connection_state == "conectado"
        ),
        "primeiro_contato_id": s.whatsapp_first_contact_message if context.role == "ADMINISTRADOR" else None,
        "primeiro_contato_habilitado": individual_send_ready,
        "primeiro_contato_motivo": individual_send_reason,
        "respostas_automaticas": False,
        "destinatarios_autorizados": authorized_test_recipients,
        "whatsapp_web_pronto": web_ready,
        "meta_configurado": meta_ready,
        "estado_conexao": connection_state if s.whatsapp_provider == "WHATSAPP_WEB" else "inativo",
    }


@channel_router.get("/web-conexao")
async def web_connection_status(
    context: SessionContext = Depends(require_role("ADMINISTRADOR")),
) -> dict:
    from ..services.whatsapp_web_control import control_web_session

    return await control_web_session(get_settings(), "status")


@channel_router.post("/web-conexao/{action}")
async def web_connection_action(
    action: str,
    context: SessionContext = Depends(require_role("ADMINISTRADOR")),
) -> dict:
    if action not in {"iniciar", "desconectar", "encerrar-sessao"}:
        raise HTTPException(status_code=404, detail="ação inválida")
    settings = get_settings()
    if settings.whatsapp_provider != "WHATSAPP_WEB" or not settings.whatsapp_web_enabled:
        raise HTTPException(status_code=503, detail="WhatsApp Web desabilitado")
    from ..services.whatsapp_web_control import control_web_session

    return await control_web_session(settings, action)


@channel_router.post("/processar-pendente")
async def process_one(
    context: SessionContext = Depends(require_role("ADMINISTRADOR")),
    session: Session = Depends(get_session),
) -> dict:
    if not context.user_id:
        raise HTTPException(
            status_code=403, detail="administrador individual obrigatório"
        )
    try:
        return {"processado": await classify_next(session, get_settings())}
    except ChannelError as exc:
        raise handle_error(exc) from exc


@channel_router.post("/enviar-texto", response_model=MensagemRead)
async def send_text(
    payload: ManualText,
    context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")),
    session: Session = Depends(get_session),
):
    try:
        return await send_manual(
            session,
            get_settings(),
            context,
            payload.conversa_id,
            payload.chave,
            payload.conteudo,
            payload.confirmar,
            payload.autorizacao_id,
        )
    except ChannelError as exc:
        session.rollback()
        raise handle_error(exc) from exc


@channel_router.post("/autorizacoes", response_model=WhatsAppAuthorizationRead)
def create_send_authorization(
    payload: WhatsAppAuthorizationCreate,
    context: SessionContext = Depends(require_role("ADMINISTRADOR", "VENDEDOR")),
    session: Session = Depends(get_session),
):
    from ..services.whatsapp import create_send_authorization as create_authorization

    try:
        authorization = create_authorization(session, get_settings(), context, payload)
    except ChannelError as exc:
        session.rollback()
        raise handle_error(exc) from exc
    return {
        "id": authorization.id,
        "conversa_id": authorization.conversa_id,
        "vendedor_id": authorization.vendedor_id,
        "destinatario_mascarado": "••••" + authorization.destinatario_e164[-4:],
        "conteudo_sha256": authorization.conteudo_sha256,
        "expira_em": authorization.expira_em,
        "consumida_em": authorization.consumida_em,
        "revogada_em": authorization.revogada_em,
    }


def handle_error(error: ChannelError) -> HTTPException:
    return HTTPException(status_code=error.status, detail=error.detail)


def require_https(request: Request) -> None:
    if request.url.scheme != "https":
        raise HTTPException(status_code=400, detail="webhook exige HTTPS")


@webhook_router.get("")
def verify_webhook(
    request: Request,
    mode: str = Query(alias="hub.mode"),
    token: str = Query(alias="hub.verify_token"),
    challenge: str = Query(alias="hub.challenge", max_length=256),
    session: Session = Depends(get_session),
) -> PlainTextResponse:
    settings = get_settings()
    require_https(request)
    try:
        enabled(settings, WhatsAppRepository(session))
    except ChannelError as exc:
        raise handle_error(exc) from exc
    if (
        mode != "subscribe"
        or not settings.whatsapp_verify_token
        or not secrets.compare_digest(
            token.encode(), settings.whatsapp_verify_token.encode()
        )
    ):
        raise HTTPException(status_code=403, detail="verificação de webhook inválida")
    return PlainTextResponse(challenge)


@webhook_router.post("")
async def receive_webhook(
    request: Request,
    signature: str | None = Header(default=None, alias="X-Hub-Signature-256"),
    session: Session = Depends(get_session),
) -> dict[str, int]:
    require_https(request)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > 262144:
            raise HTTPException(status_code=413, detail="webhook excede limite")
    settings = get_settings()
    if not valid_signature(bytes(body), signature, settings.whatsapp_app_secret):
        raise HTTPException(status_code=403, detail="assinatura de webhook inválida")
    try:
        payload = json.loads(body)
        return ingest(session, settings, payload)
    except ChannelError as exc:
        session.rollback()
        raise handle_error(exc) from exc
    except (ValueError, TypeError, KeyError, AttributeError) as exc:
        session.rollback()
        raise HTTPException(status_code=400, detail="payload inválido") from exc


@webhook_router.post("/events")
async def receive_web_event(
    request: Request,
    signature: str | None = Header(default=None, alias="X-Central-WhatsApp-Web-Signature"),
    session: Session = Depends(get_session),
) -> dict[str, int]:
    """Entrada somente loopback do processo Baileys, com HMAC próprio."""
    body = await request.body()
    settings = get_settings()
    expected = "sha256=" + hmac.new(
        (settings.whatsapp_web_event_secret or "").encode(), body, hashlib.sha256
    ).hexdigest()
    if (
        settings.whatsapp_provider != "WHATSAPP_WEB"
        or not settings.whatsapp_web_enabled
        or not settings.whatsapp_web_event_secret
        or not signature
        or not hmac.compare_digest(signature, expected)
    ):
        raise HTTPException(status_code=403, detail="evento local inválido")
    try:
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise TypeError()
        if payload.get("kind") == "receipt":
            record_web_receipt(
                session, settings, payload["external_id"], payload["status"], str(payload["timestamp"])
            )
            return {"recibos": 1}
        normalized = {
            "object": "whatsapp_business_account",
            "entry": [{"id": "whatsapp-web-local", "changes": [{
                "field": "messages",
                "value": {"metadata": {"phone_number_id": "whatsapp-web-local"}, "messages": [{
                    "id": payload["external_id"],
                    "from": str(payload["from"]).removeprefix("+"),
                    "type": "text",
                    "text": {"body": payload["body"]},
                    "timestamp": str(payload["timestamp"]),
                }]},
            }]}],
        }
        settings.whatsapp_waba_id = "whatsapp-web-local"
        settings.whatsapp_phone_number_id = "whatsapp-web-local"
        return ingest(session, settings, normalized)
    except (ChannelError, KeyError, TypeError, ValueError, AttributeError) as exc:
        session.rollback()
        if isinstance(exc, ChannelError):
            raise handle_error(exc) from exc
        raise HTTPException(status_code=400, detail="evento local inválido") from exc
