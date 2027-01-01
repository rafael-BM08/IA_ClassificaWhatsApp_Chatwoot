"""Orquestra canal de homologação, sem automação de envio ou campanhas reais."""

import hashlib
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from ..api.security import SessionContext
from ..config import Settings
from ..core.enums import ConversationState
from ..core.state_machine import transition
from ..integrations.whatsapp import (
    MetaProvider,
    ProviderError,
    SimulatedProvider,
    WhatsAppWebProvider,
)
from ..models import (
    Campanha,
    ClassificacaoIA,
    Conversa,
    HistoricoEvento,
    Mensagem,
    Usuario,
    WhatsAppAutorizacao,
)
from ..models.entities import WhatsAppEnvio, WhatsAppEvento
from ..repositories.message_authors import record_author
from ..repositories.whatsapp import ChannelGuardError, WhatsAppRepository
from ..schemas.conversations import WhatsAppAuthorizationCreate
from .campaign_lifecycle import campaign_block_reason
from .classification_flow import classify_persisted
from .pendencias_promocionais import (
    create_for_incoming_message,
    has_open_pending,
    resolve_followup_message_pending,
)

logger = logging.getLogger(__name__)
RANK = {
    "SOLICITADO": 0,
    "INCERTO": 0,
    "ACEITO_API": 1,
    "FALHA": 2,
    "ENVIADO": 2,
    "ENTREGUE": 3,
    "LIDO": 4,
}
STATUS = {"sent": "ENVIADO", "delivered": "ENTREGUE", "read": "LIDO", "failed": "FALHA"}


def channel_mode(provider: str) -> str:
    return {"SIMULADO": "SIMULADA", "META": "REAL", "WHATSAPP_WEB": "WHATSAPP_WEB"}[provider]


def uses_single_recipient_test(settings: Settings) -> bool:
    return (
        settings.whatsapp_provider == "WHATSAPP_WEB"
        and settings.whatsapp_current_db_test_send_enabled
    )


class ChannelError(ValueError):
    def __init__(self, detail: str, status: int = 409) -> None:
        self.detail = detail
        self.status = status
        super().__init__(detail)


def enabled(
    settings: Settings,
    repo: WhatsAppRepository,
    *,
    allow_local_homologation_test: bool = False,
) -> None:
    if (
        not settings.whatsapp_enabled
        or not settings.homologation_enabled
        or settings.whatsapp_provider not in ("SIMULADO", "META", "WHATSAPP_WEB")
    ):
        raise ChannelError("canal WhatsApp de homologação desabilitado", 503)
    if settings.whatsapp_provider in ("META", "WHATSAPP_WEB") and not (
        settings.whatsapp_live_authorized and settings.whatsapp_external_backup_verified
    ):
        raise ChannelError(
            "comunicação real sem autorização ou backup externo validado", 503
        )
    if settings.whatsapp_provider == "WHATSAPP_WEB" and not settings.whatsapp_web_enabled:
        raise ChannelError("WhatsApp Web desabilitado", 503)
    try:
        if allow_local_homologation_test and settings.whatsapp_current_db_test_send_enabled:
            url = make_url(settings.database_url)
            if (
                settings.environment.lower() not in {"homologacao", "homologation"}
                or url.host not in {"127.0.0.1", "localhost"}
                or not url.database
                or not url.port
            ):
                raise ChannelGuardError(
                    "teste WhatsApp exige ambiente de homologação e banco local explícito"
                )
            repo.assert_local_homologation_role(url.database, url.port)
        else:
            repo.assert_isolated_role()
    except ChannelGuardError as exc:
        raise ChannelError(str(exc), 503) from exc


def event_time(value: str) -> datetime:
    try:
        when = datetime.fromtimestamp(int(value), UTC)
    except (ValueError, TypeError, OverflowError, OSError) as exc:
        raise ChannelError("timestamp inválido", 400) from exc
    if when > datetime.now(UTC) + timedelta(seconds=60):
        raise ChannelError("timestamp futuro inválido", 400)
    return when


def audit(
    session: Session,
    conversation: Conversa,
    event: str,
    actor: str | None = None,
    detail: str | None = None,
) -> None:
    session.add(
        HistoricoEvento(
            conversa_id=conversation.id,
            evento=event,
            origem="WHATSAPP",
            responsavel_id=uuid.UUID(actor) if actor else None,
            detalhes=detail,
        )
    )


def ingest(session: Session, settings: Settings, payload: dict) -> dict[str, int]:
    repo = WhatsAppRepository(session)
    enabled(settings, repo, allow_local_homologation_test=True)
    received = ignored = 0
    if not settings.whatsapp_waba_id or not settings.whatsapp_phone_number_id:
        raise ChannelError("identificação do canal não configurada", 503)
    if payload.get("object") != "whatsapp_business_account":
        raise ChannelError("objeto de webhook inválido", 400)
    for entry in payload.get("entry", []):
        if entry.get("id") != settings.whatsapp_waba_id:
            ignored += 1
            continue
        for change in entry.get("changes", []):
            value = change.get("value", {})
            if (
                change.get("field") != "messages"
                or value.get("metadata", {}).get("phone_number_id")
                != settings.whatsapp_phone_number_id
            ):
                ignored += 1
                continue
            for item in value.get("messages", []):
                if item.get("type") != "text":
                    ignored += 1
                    continue
                external = item.get("id", "")
                sender = item.get("from", "")
                phone = (
                    "+" + sender if isinstance(sender, str) and sender.isdigit() else ""
                )
                if not external or len(external) > 200 or item.get("type") != "text":
                    ignored += 1
                    continue
                if uses_single_recipient_test(settings):
                    client = repo.authorized_test_client(phone)
                else:
                    client = repo.client(phone) if phone in settings.whatsapp_allowed_numbers else None
                if (
                    not client
                    or not client.homologacao
                    or not client.ativo
                    or not client.autorizado_mensagens_teste
                    or client.bloqueado
                ):
                    ignored += 1
                    continue
                repo.lock("client:" + client.telefone_e164)
                origin = (
                    "wa-in:"
                    + hashlib.sha256(
                        (
                            str(settings.whatsapp_phone_number_id) + ":" + external
                        ).encode()
                    ).hexdigest()
                )
                if repo.message_by_origin(origin):
                    # WhatsApp may redeliver the same event. A previously
                    # persisted message is an idempotent success, not a rejection.
                    received += 1
                    continue
                content = item.get("text", {}).get("body", "")
                if (
                    not isinstance(content, str)
                    or not content.strip()
                    or len(content) > 4096
                ):
                    ignored += 1
                    continue
                conversation = repo.conversation(client.id)
                message = Mensagem(
                    conversa_id=conversation.id,
                    origem_id=origin,
                    direcao="ENTRADA",
                    conteudo=content,
                    modo=channel_mode(settings.whatsapp_provider),
                    status_envio="RECEBIDA",
                )
                session.add(message)
                session.flush()
                create_for_incoming_message(
                    session, client.id, conversation.id, message
                )
                session.add(
                    WhatsAppEvento(
                        chave=origin,
                        externo_id=external,
                        tipo="ENTRADA",
                        estado="PENDENTE_CLASSIFICACAO",
                        mensagem_id=message.id,
                        ocorrido_em=event_time(item.get("timestamp")),
                    )
                )
                audit(session, conversation, "WHATSAPP_ENTRADA_PERSISTIDA")
                received += 1
            for item in value.get("statuses", []):
                external = item.get("id", "")
                status = STATUS.get(item.get("status"))
                if not external or len(external) > 200 or not status:
                    ignored += 1
                    continue
                key = (
                    "wa-status:"
                    + hashlib.sha256(
                        f"{external}:{status}:{item.get('timestamp')}".encode()
                    ).hexdigest()
                )
                repo.lock("status:" + external)
                if repo.event(key):
                    ignored += 1
                    continue
                delivery = repo.delivery_external(external)
                event = WhatsAppEvento(
                    chave=key,
                    externo_id=external,
                    tipo="STATUS",
                    estado=status,
                    ocorrido_em=event_time(item.get("timestamp")),
                    mensagem_id=delivery.mensagem_id if delivery else None,
                )
                session.add(event)
                session.flush()
                if delivery:
                    apply_status(session, delivery, event)
                else:
                    reconcile_audit_receipt(session, "META", external, status, event.ocorrido_em)
                received += 1
    session.commit()
    if ignored:
        logger.info(
            "WhatsApp: eventos ignorados=%d; conteúdo e remetentes omitidos", ignored
        )
    return {"recebidos": received, "ignorados": ignored}


def apply_status(
    session: Session, delivery: WhatsAppEnvio, event: WhatsAppEvento
) -> None:
    message = session.get(Mensagem, delivery.mensagem_id)
    event.mensagem_id = message.id
    current = message.status_envio.removeprefix("SIMULADA_")
    if RANK.get(event.estado, 0) > RANK.get(current, 0) or (
        event.estado == "FALHA"
        and current in ["SOLICITADO", "INCERTO", "ACEITO_API", "ENVIADO"]
    ):
        delivery.estado = (
            "SIMULADA_" + event.estado if delivery.provedor == "SIMULADO" else event.estado
        )
        message.status_envio = delivery.estado
        session.execute(text("UPDATE central_av.whatsapp_auditoria_envios SET estado=:estado, atualizado_em=now() WHERE envio_id=:id"), {"estado": delivery.estado, "id": delivery.id})
    conversation = session.get(Conversa, message.conversa_id)
    audit(session, conversation, "WHATSAPP_STATUS", detail=event.estado)


def reconcile_audit_receipt(session: Session, provider: str, external: str, state: str, occurred: datetime) -> bool:
    """Registra recibo autenticado mesmo quando a mensagem original foi removida."""
    if provider not in ("META", "WHATSAPP_WEB") or not external or len(external) > 200 or state not in STATUS.values():
        raise ChannelError("recibo inválido", 422)
    repo = WhatsAppRepository(session)
    repo.lock("status:" + external)
    row = session.execute(text("""SELECT envio_id, estado FROM central_av.whatsapp_auditoria_envios
        WHERE provedor=:provider AND externo_id=:external FOR UPDATE"""),
        {"provider": provider, "external": external}).mappings().first()
    key = hashlib.sha256(f"{provider}:{external}:{state}".encode()).hexdigest()
    inserted = session.execute(text("""INSERT INTO central_av.whatsapp_recibos_auditoria
        (chave, provedor, externo_id, estado, ocorrido_em, envio_id)
        VALUES (:key, :provider, :external, :state, :occurred, :envio)
        ON CONFLICT (chave) DO NOTHING RETURNING chave"""),
        {"key": key, "provider": provider, "external": external, "state": state,
         "occurred": occurred, "envio": row["envio_id"] if row else None}).scalar_one_or_none()
    if inserted and row:
        current = row["estado"].removeprefix("SIMULADA_")
        if RANK.get(state, 0) > RANK.get(current, 0) or (state == "FALHA" and current in ("SOLICITADO", "INCERTO", "ACEITO_API", "ENVIADO")):
            session.execute(text("UPDATE central_av.whatsapp_auditoria_envios SET estado=:state, atualizado_em=now() WHERE envio_id=:id"), {"state": state, "id": row["envio_id"]})
    return inserted is not None


def record_web_receipt(
    session: Session, settings: Settings, external: str, status: str, timestamp: str
) -> None:
    if not external or len(external) > 200 or status not in STATUS:
        raise ChannelError("recibo inválido", 422)
    repo = WhatsAppRepository(session)
    enabled(settings, repo, allow_local_homologation_test=True)
    repo.lock("status:" + external)
    delivery = repo.delivery_external(external)
    if delivery is None:
        reconcile_audit_receipt(session, "WHATSAPP_WEB", external, STATUS[status], event_time(timestamp))
        session.commit()
        return
    if delivery.provedor != "WHATSAPP_WEB":
        raise ChannelError("recibo não corresponde ao provedor", 409)
    key = f"web-ack:{external}:{status}"
    if not repo.event(key):
        event = WhatsAppEvento(chave=key, externo_id=external, tipo="STATUS",
                               estado=STATUS[status], ocorrido_em=event_time(timestamp),
                               mensagem_id=delivery.mensagem_id)
        session.add(event)
        apply_status(session, delivery, event)
    session.commit()


async def classify_next(session: Session, settings: Settings) -> bool:
    repo = WhatsAppRepository(session)
    enabled(settings, repo, allow_local_homologation_test=True)
    job = repo.next_job()
    if job is None:
        session.rollback()
        return False
    message = session.get(Mensagem, job.mensagem_id)
    if message is None:
        job.estado = "IGNORADA_MENSAGEM_AUSENTE"
        session.commit()
        return True
    conversation = repo.locked_conversation(message.conversa_id)
    if conversation is None:
        job.estado = "IGNORADA_CONVERSA_AUSENTE"
        session.commit()
        return True

    prior_classification = session.scalar(
        select(ClassificacaoIA.id)
        .where(ClassificacaoIA.conversa_id == conversation.id)
        .limit(1)
    )
    human_handoff_states = {
        ConversationState.INTERESSE_DETECTADO,
        ConversationState.AGUARDANDO_HUMANO,
        ConversationState.ATENDIMENTO_HUMANO,
    }
    if prior_classification or ConversationState(conversation.estado) in human_handoff_states:
        job.estado = "IGNORADA_POS_PRIMEIRA_RESPOSTA"
        resolve_followup_message_pending(session, message.id)
        session.commit()
        return True

    await classify_persisted(
        session, conversation, message, settings, keep_state=True, commit=False
    )
    job.estado = "CLASSIFICADA"
    session.commit()
    return True


async def send_manual(
    session: Session,
    settings: Settings,
    context: SessionContext,
    conversation_id: uuid.UUID,
    key: uuid.UUID,
    content: str,
    confirm: bool,
    authorization_id: uuid.UUID | None = None,
) -> Mensagem:
    repo = WhatsAppRepository(session)
    enabled(settings, repo, allow_local_homologation_test=True)
    if settings.whatsapp_first_contact_message:
        raise ChannelError("janela exclusiva para primeiro contato individual", 403)
    if not context.user_id or context.role not in ("ADMINISTRADOR", "VENDEDOR"):
        raise ChannelError("operador individual obrigatório", 403)
    if not confirm:
        raise ChannelError("confirmação individual obrigatória", 422)
    repo.lock("send:" + str(key))
    previous = repo.delivery(str(key))
    if previous:
        message = session.get(Mensagem, previous.mensagem_id)
        if (
            message.conversa_id != conversation_id
            or message.conteudo != content
            or message.origem_id != f"wa-out:{context.user_id}:{key}"
        ):
            raise ChannelError("chave já utilizada por outra solicitação")
        if previous.estado in ("SOLICITADO", "INCERTO", "FALHA"):
            raise ChannelError(
                "tentativa já registrada; conferir resultado antes de reenviar"
            )
        return message
    conversation = repo.locked_conversation(conversation_id)
    if not conversation:
        raise ChannelError("conversa não encontrada", 404)
    if conversation.estado != "ATENDIMENTO_HUMANO" or (
        context.role == "VENDEDOR"
        and conversation.vendedor_id != uuid.UUID(context.user_id)
    ):
        raise ChannelError("atendimento não está autorizado para este operador", 403)
    client = repo.client(conversation.cliente.telefone_e164)
    if (
        (not repo.is_authorized_test_recipient(client.telefone_e164)
         if uses_single_recipient_test(settings)
         else client.telefone_e164 not in settings.whatsapp_allowed_numbers)
        or not (
            client.ativo and client.homologacao and client.autorizado_mensagens_teste
        )
        or client.bloqueado
    ):
        raise ChannelError("destinatário não elegível para resposta de teste", 403)
    mode = channel_mode(settings.whatsapp_provider)
    last = repo.channel_last_incoming(conversation_id, mode)
    if last is None or last.ocorrido_em < datetime.now(UTC) - timedelta(hours=24):
        raise ChannelError("texto livre exige mensagem do cliente nas últimas 24 horas")
    if repo.uncertain_delivery(conversation_id):
        raise ChannelError(
            "existe solicitação sem resultado confirmado; concilie antes de novo envio"
        )
    if (
        settings.whatsapp_provider in ("META", "WHATSAPP_WEB")
        and not settings.whatsapp_external_send_enabled
    ):
        raise ChannelError("envio externo desabilitado", 403)
    if settings.whatsapp_provider == "WHATSAPP_WEB":
        if authorization_id is None:
            raise ChannelError("autorização individual obrigatória", 403)
        authorization = session.scalar(
            select(WhatsAppAutorizacao)
            .where(WhatsAppAutorizacao.id == authorization_id)
            .with_for_update()
        )
        now = datetime.now(UTC)
        if (
            authorization is None
            or authorization.conversa_id != conversation.id
            or authorization.vendedor_id != conversation.vendedor_id
            or (
                context.role == "VENDEDOR"
                and authorization.vendedor_id != uuid.UUID(context.user_id)
            )
            or authorization.destinatario_e164 != client.telefone_e164
            or authorization.conteudo_sha256 != hashlib.sha256(content.encode()).hexdigest()
            or authorization.expira_em <= now
            or authorization.consumida_em is not None
            or authorization.revogada_em is not None
        ):
            raise ChannelError("autorização individual inválida, expirada ou já consumida", 403)
        authorization.consumida_em = now
        audit(session, conversation, "WHATSAPP_AUTORIZACAO_CONSUMIDA", context.user_id)
    return await _deliver(session, settings, context, conversation, client.telefone_e164,
                          str(key), f"wa-out:{context.user_id}:{key}", content)


def create_send_authorization(
    session: Session,
    settings: Settings,
    context: SessionContext,
    payload: WhatsAppAuthorizationCreate,
) -> WhatsAppAutorizacao:
    repo = WhatsAppRepository(session)
    enabled(settings, repo, allow_local_homologation_test=True)
    if settings.whatsapp_provider != "WHATSAPP_WEB" or not settings.whatsapp_external_send_enabled:
        raise ChannelError("autorização só pode ser criada para envio WhatsApp Web habilitado", 403)
    conversation = repo.locked_conversation(payload.conversa_id)
    if conversation is None or conversation.estado != "ATENDIMENTO_HUMANO":
        raise ChannelError("conversa deve estar em atendimento humano", 409)
    if conversation.vendedor_id != payload.vendedor_id:
        raise ChannelError("vendedor não é o responsável pela conversa", 403)
    if context.role == "VENDEDOR" and context.user_id != str(payload.vendedor_id):
        raise ChannelError("somente o vendedor responsável pode criar a autorização", 403)
    vendor = session.get(Usuario, payload.vendedor_id)
    if vendor is None or not vendor.ativo or vendor.tipo_usuario != "VENDEDOR":
        raise ChannelError("vendedor inválido", 403)
    client = repo.client(conversation.cliente.telefone_e164)
    if (
        client is None
        or payload.destinatario_e164 != client.telefone_e164
        or (not repo.is_authorized_test_recipient(client.telefone_e164)
            if uses_single_recipient_test(settings)
            else client.telefone_e164 not in settings.whatsapp_allowed_numbers)
        or not (client.ativo and client.homologacao and client.autorizado_mensagens_teste)
        or client.bloqueado
    ):
        raise ChannelError("destinatário não elegível para autorização", 403)
    last = repo.channel_last_incoming(conversation.id, channel_mode(settings.whatsapp_provider))
    if last is None or last.ocorrido_em < datetime.now(UTC) - timedelta(hours=24):
        raise ChannelError("texto livre exige mensagem do cliente nas últimas 24 horas", 409)
    now = datetime.now(UTC)
    content_hash = hashlib.sha256(payload.conteudo.encode()).hexdigest()
    active = session.scalar(
        select(WhatsAppAutorizacao)
        .where(
            WhatsAppAutorizacao.conversa_id == conversation.id,
            WhatsAppAutorizacao.consumida_em.is_(None),
            WhatsAppAutorizacao.revogada_em.is_(None),
            WhatsAppAutorizacao.expira_em > now,
        )
        .with_for_update()
    )
    if active is not None:
        if (
            active.vendedor_id == payload.vendedor_id
            and active.destinatario_e164 == client.telefone_e164
            and active.conteudo_sha256 == content_hash
        ):
            audit(session, conversation, "WHATSAPP_AUTORIZACAO_REUTILIZADA", context.user_id, str(active.id))
            session.commit()
            return active
        active.revogada_em = now
        audit(session, conversation, "WHATSAPP_AUTORIZACAO_REVOGADA", context.user_id, str(active.id))
    authorization = WhatsAppAutorizacao(
        conversa_id=conversation.id,
        vendedor_id=payload.vendedor_id,
        destinatario_e164=client.telefone_e164,
        conteudo_sha256=content_hash,
        expira_em=now + timedelta(seconds=payload.validade_segundos),
    )
    session.add(authorization)
    session.flush()
    audit(session, conversation, "WHATSAPP_AUTORIZACAO_CRIADA", context.user_id, str(authorization.id))
    session.commit()
    session.refresh(authorization)
    return authorization


async def first_contact(session: Session, settings: Settings, context: SessionContext,
                        source_id: uuid.UUID, confirm: bool, retry: bool = False,
                        *, campaign_dispatch: bool = False) -> Mensagem:
    repo = WhatsAppRepository(session)
    enabled(settings, repo, allow_local_homologation_test=True)
    if context.role not in ("ADMINISTRADOR", "VENDEDOR") or not context.user_id or not confirm:
        raise ChannelError("confirmação por operador individual obrigatória", 403)
    if campaign_dispatch and (retry or not settings.whatsapp_campaign_send_enabled):
        raise ChannelError("envio pela campanha desabilitado", 403)
    if (
        settings.whatsapp_provider != "WHATSAPP_WEB"
        or not settings.whatsapp_external_send_enabled
        or not settings.whatsapp_current_db_test_send_enabled
    ):
        raise ChannelError("oferta fora da autorização de envio individual", 403)
    source = session.get(Mensagem, source_id)
    if not source or not source.campanha_id or source.direcao != "SAIDA" or source.modo != "SIMULADA":
        raise ChannelError("selecione uma oferta simulada", 422)
    campaign = session.get(Campanha, source.campanha_id)
    if campaign is None or campaign_block_reason(campaign):
        raise ChannelError("campanha fora da vigência ou arquivada", 409)
    if context.role == "VENDEDOR" and (
        campaign is None or campaign.responsavel_id != uuid.UUID(context.user_id)
    ):
        raise ChannelError("campanha não pertence ao vendedor", 403)
    if not retry and not campaign_dispatch:
        latest_offer_id = session.scalar(
            select(Mensagem.id)
            .where(
                Mensagem.conversa_id == source.conversa_id,
                Mensagem.campanha_id.is_not(None),
                Mensagem.direcao == "SAIDA",
                Mensagem.modo == "SIMULADA",
            )
            .order_by(Mensagem.created_at.desc())
            .limit(1)
        )
        if isinstance(latest_offer_id, uuid.UUID) and latest_offer_id != source.id:
            raise ChannelError(
                "envie somente a oferta simulada mais recente desta conversa"
            )
    key = f"primeiro:{source.id}"
    repo.lock(key)
    original = None
    if retry:
        original = repo.delivery(key)
        if not original or original.estado not in ("ACEITO_API", "FALHA", "INCERTO"):
            raise ChannelError("envio anterior inelegível para reenvio manual")
        key = f"reenvio:{source.id}"
        repo.lock(key)
    if repo.delivery(key):
        raise ChannelError("já existe tentativa para esta oferta; consulte o histórico")
    conversation = repo.locked_conversation(source.conversa_id)
    if not conversation or conversation.estado not in {
        ConversationState.PROMOCAO_ENVIADA.value,
        ConversationState.AGUARDANDO_RESPOSTA.value,
        ConversationState.INTERESSE_DETECTADO.value,
    }:
        raise ChannelError(
            "nova oferta de homologação só pode ser enviada antes do atendimento humano, "
            "com conversa em promoção enviada, aguardando resposta ou interesse detectado"
        )
    client = repo.client(conversation.cliente.telefone_e164)
    if (not client or not repo.is_authorized_test_recipient(client.telefone_e164)
            or not (client.ativo and client.homologacao and client.autorizado_mensagens_teste)
            or client.bloqueado or client.retencao_promocional or has_open_pending(session, client.id)):
        raise ChannelError("destinatário inelegível para oferta individual", 403)
    if source.origem_id != f"simulacao:{source.campanha_id}:{client.id}":
        raise ChannelError("a oferta simulada nao corresponde a esta campanha e cliente")
    if not retry and not campaign_dispatch:
        last_campaign_send = session.scalar(
            select(Mensagem)
            .where(
                Mensagem.conversa_id == conversation.id,
                Mensagem.campanha_id.is_not(None),
                Mensagem.direcao == "SAIDA",
                Mensagem.modo == channel_mode(settings.whatsapp_provider),
            )
            .order_by(Mensagem.created_at.desc())
            .limit(1)
        )
        last_incoming_message = session.scalar(
            select(Mensagem)
            .where(
                Mensagem.conversa_id == conversation.id,
                Mensagem.direcao == "ENTRADA",
                Mensagem.modo == channel_mode(settings.whatsapp_provider),
            )
            .order_by(Mensagem.created_at.desc())
            .limit(1)
        )
        if isinstance(last_campaign_send, Mensagem) and (
            not isinstance(last_incoming_message, Mensagem)
            or last_incoming_message.created_at <= last_campaign_send.created_at
        ):
            raise ChannelError(
                "aguarde uma resposta do cliente à última oferta antes de enviar outra"
            )
    if repo.uncertain_delivery(
        conversation.id,
        exclude_message_id=original.mensagem_id if original is not None else None,
    ):
        raise ChannelError("existe outra tentativa com resultado incerto nesta conversa; confira o historico antes de enviar")
    image = getattr(campaign, "imagem_dados", None) if campaign is not None else None
    content = re.sub(r"\n*Simulação de homologação\s*[—–-]\s*envio real desabilitado\.\s*$", "", source.conteudo, flags=re.IGNORECASE).rstrip()
    content = "Oferta em imagem (homologação)" if image else "Teste de homologação\n\n" + content
    if len(content) > 4096:
        raise ChannelError("oferta excede o limite da mensagem", 422)
    message = await _deliver(
        session,
        settings,
        context,
        conversation,
        client.telefone_e164,
        key,
        key,
        content,
        source.campanha_id,
        image=image,
        image_mime=campaign.imagem_mime if image else None,
    )
    current_conversation = repo.locked_conversation(conversation.id)
    if current_conversation is not None and current_conversation.estado in {
        ConversationState.AGUARDANDO_RESPOSTA.value,
        ConversationState.INTERESSE_DETECTADO.value,
    }:
        newer_incoming = session.scalar(
            select(Mensagem.id)
            .where(
                Mensagem.conversa_id == conversation.id,
                Mensagem.direcao == "ENTRADA",
                Mensagem.modo == channel_mode(settings.whatsapp_provider),
                Mensagem.created_at > message.created_at,
            )
            .limit(1)
        )
        if newer_incoming is None:
            current_conversation.estado = transition(
                ConversationState(current_conversation.estado),
                ConversationState.PROMOCAO_ENVIADA,
            ).value
    if current_conversation is not None:
        audit(
            session,
            current_conversation,
            "WHATSAPP_OFERTA_HOMOLOGACAO_ENVIADA",
            context.user_id,
            f"campanha={source.campanha_id}; mensagem_simulada={source.id}",
        )
    session.commit()
    return message


async def send_additional_campaign_image(
    session: Session, settings: Settings, context: SessionContext,
    source: Mensagem, phone: str, position: int, image: bytes, mime: str,
) -> Mensagem | None:
    """One durable, non-retried delivery per campaign photo and recipient."""
    campaign = session.get(Campanha, source.campanha_id)
    if campaign is None:
        raise ChannelError("campanha indisponível", 409)
    session.refresh(campaign)
    if campaign_block_reason(campaign):
        raise ChannelError("campanha fora da vigência ou arquivada", 409)
    key = f"campanha-foto:{source.id}:{position}"
    previous = WhatsAppRepository(session).delivery(key)
    if previous is not None:
        if previous.estado not in {"ACEITO_API", "ENVIADO", "ENTREGUE", "LIDO"}:
            raise ChannelError("imagem já possui tentativa sem confirmação; confira o histórico", 409)
        return None
    conversation = session.get(Conversa, source.conversa_id)
    if conversation is None:
        raise ChannelError("conversa da campanha indisponível", 409)
    return await _deliver(
        session, settings, context, conversation, phone, key, key,
        "Oferta em imagem (continuação)", source.campanha_id,
        image=image, image_mime=mime,
    )


async def _deliver(session: Session, settings: Settings, context: SessionContext,
                   conversation: Conversa, phone: str, key: str, origin: str,
                   content: str, campaign_id: uuid.UUID | None = None,
                   *, image: bytes | None = None, image_mime: str | None = None) -> Mensagem:
    repo = WhatsAppRepository(session)
    audit_id = uuid.uuid4()
    reserved = session.execute(text("""INSERT INTO central_av.whatsapp_auditoria_envios
        (envio_id, chave, origem_id, provedor, estado, solicitado_em, atualizado_em)
        VALUES (:id, :chave, :origem, :provedor, 'SOLICITADO', now(), now())
        ON CONFLICT DO NOTHING RETURNING envio_id"""),
        {"id": audit_id, "chave": key, "origem": origin, "provedor": settings.whatsapp_provider}).scalar_one_or_none()
    if reserved is None:
        raise ChannelError("operação já registrada na auditoria; não reenviar")
    message = Mensagem(
        conversa_id=conversation.id,
        origem_id=origin,
        campanha_id=campaign_id,
        direcao="SAIDA",
        conteudo=content,
        modo=channel_mode(settings.whatsapp_provider),
        status_envio="SOLICITADO",
    )
    session.add(message)
    session.flush()
    if origin.startswith("wa-out:") and context.user_id:
        record_author(session, message, uuid.UUID(context.user_id))
    delivery = WhatsAppEnvio(
        id=audit_id,
        chave=str(key),
        mensagem_id=message.id,
        provedor=settings.whatsapp_provider,
        estado="SOLICITADO",
    )
    session.add(delivery)
    audit(session, conversation, "WHATSAPP_ENVIO_SOLICITADO", context.user_id)
    # Reserva durável antes do HTTP. Reinício ou timeout nunca dispara retry automático.
    session.commit()
    try:
        if settings.whatsapp_provider == "META":
            provider = MetaProvider(settings)
        elif settings.whatsapp_provider == "WHATSAPP_WEB":
            provider = WhatsAppWebProvider(settings)
        else:
            provider = SimulatedProvider()
        if image is not None:
            if not isinstance(provider, WhatsAppWebProvider) or not image_mime:
                raise ProviderError("PROVEDOR_SEM_SUPORTE_IMAGEM")
            result = await provider.send_image(phone, image, image_mime)
        else:
            result = await provider.send_text(phone, content)
    except ProviderError as exc:
        message.status_envio = delivery.estado = "INCERTO" if exc.uncertain else "FALHA"
        session.execute(text("UPDATE central_av.whatsapp_auditoria_envios SET estado=:estado, atualizado_em=now() WHERE envio_id=:id"), {"estado": delivery.estado, "id": audit_id})
        audit(session, conversation, "WHATSAPP_ENVIO_FALHOU", context.user_id, exc.code)
        session.commit()
        raise ChannelError(
            f"falha de envio registrada (código: {exc.code}); confira o WhatsApp antes de usar o reenvio manual", 502
        ) from exc
    delivery.externo_id = result.external_id
    delivery.estado = message.status_envio = result.state
    session.execute(text("UPDATE central_av.whatsapp_auditoria_envios SET estado=:estado, externo_id=:externo, atualizado_em=now() WHERE envio_id=:id"), {"estado": result.state, "externo": result.external_id, "id": audit_id})
    audit(
        session, conversation, "WHATSAPP_ENVIO_RESULTADO", context.user_id, result.state
    )
    if result.external_id:
        repo.lock("status:" + result.external_id)
        session.flush()
        for event in repo.status_events(result.external_id):
            apply_status(session, delivery, event)
    session.commit()
    return message
