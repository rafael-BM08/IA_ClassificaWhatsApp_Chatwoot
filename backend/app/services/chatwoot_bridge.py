"""Sincroniza mensagens e triagem da Central com a caixa API do Chatwoot."""

import asyncio
import logging
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import httpx
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import aliased

from ..config import get_settings
from ..core.enums import ConversationState
from ..core.state_machine import transition
from ..db.session import SessionLocal
from ..models import (
    Atendimento,
    Campanha,
    ClassificacaoIA,
    ClassificacaoRevisao,
    Cliente,
    Conversa,
    HistoricoEvento,
    Mensagem,
    Usuario,
)

logger = logging.getLogger(__name__)
_CHATWOOT_STATUS_POLL_INTERVAL_SECONDS = 15
_last_chatwoot_status_poll = 0.0


def sync_db_path() -> Path:
    settings = get_settings()
    path = Path(settings.chatwoot_sync_database)
    if not path.is_absolute():
        path = Path(__file__).resolve().parents[3] / path
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def ensure_sync_tables(db: sqlite3.Connection) -> None:
    db.execute("""CREATE TABLE IF NOT EXISTS central_contacts (
        central_client_id TEXT PRIMARY KEY, source_id TEXT NOT NULL,
        name TEXT NOT NULL, phone_number TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS central_conversations (
        central_conversation_id TEXT PRIMARY KEY, central_client_id TEXT NOT NULL,
        chatwoot_conversation_id INTEGER NOT NULL, source_id TEXT NOT NULL
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS forwarded_messages (
        central_message_id TEXT PRIMARY KEY, central_conversation_id TEXT NOT NULL,
        chatwoot_message_id INTEGER, status TEXT NOT NULL DEFAULT 'PENDENTE'
    )""")
    db.execute("""CREATE TABLE IF NOT EXISTS classification_sync (
        central_conversation_id TEXT PRIMARY KEY, classification_id TEXT NOT NULL,
        status TEXT NOT NULL, updated_at TEXT NOT NULL
    )""")


async def chatwoot_public_request(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    payload: dict | None = None,
) -> dict:
    try:
        response = await client.request(method, url, json=payload)
        response.raise_for_status()
        result = response.json()
    except Exception as exc:  # URLs e dados de clientes nao vao para logs
        raise RuntimeError("Chatwoot indisponivel ou recusou a solicitacao") from exc
    if not isinstance(result, dict):
        raise TypeError("Resposta inesperada do Chatwoot")
    return result


async def forward_to_remote_chatwoot(
    message: dict[str, str], client: httpx.AsyncClient
) -> str:
    settings = get_settings()
    if not settings.chatwoot_public_url or not settings.chatwoot_inbox_identifier:
        raise RuntimeError("Chatwoot remoto nao configurado")
    root = (
        settings.chatwoot_public_url.rstrip("/")
        + "/public/api/v1/inboxes/"
        + quote(settings.chatwoot_inbox_identifier, safe="")
    )
    db_path = sync_db_path()
    with closing(sqlite3.connect(db_path)) as db, db:
        ensure_sync_tables(db)
        forwarded = db.execute(
            "SELECT chatwoot_message_id, status FROM forwarded_messages WHERE central_message_id = ?",
            (message["central_message_id"],),
        ).fetchone()
        if forwarded:
            return "duplicate" if forwarded[1] == "CONFIRMADO" else "incerto"
        contact = db.execute(
            "SELECT source_id FROM central_contacts WHERE central_client_id = ?",
            (message["central_client_id"],),
        ).fetchone()
        conversation = db.execute(
            "SELECT chatwoot_conversation_id, source_id FROM central_conversations WHERE central_conversation_id = ?",
            (message["central_conversation_id"],),
        ).fetchone()

    if not contact:
        contact_result = await chatwoot_public_request(
            client,
            "POST",
            root + "/contacts",
            {"name": message["name"], "phone_number": message["phone_number"]},
        )
        source_id = contact_result.get("source_id")
        if not source_id:
            contact_inboxes = contact_result.get("contact_inboxes") or []
            if contact_inboxes:
                source_id = contact_inboxes[0].get("source_id")
        if not isinstance(source_id, str) or not source_id:
            raise RuntimeError("Chatwoot nao retornou o identificador do contato")
        with closing(sqlite3.connect(db_path)) as db, db:
            ensure_sync_tables(db)
            db.execute(
                "INSERT OR IGNORE INTO central_contacts (central_client_id, source_id, name, phone_number) VALUES (?, ?, ?, ?)",
                (message["central_client_id"], source_id, message["name"], message["phone_number"]),
            )
        contact = (source_id,)

    source_id = contact[0]
    if not conversation:
        conversation_result = await chatwoot_public_request(
            client,
            "POST",
            root + "/contacts/" + quote(source_id, safe="") + "/conversations",
            {},
        )
        conversation_id = conversation_result.get("id")
        if not isinstance(conversation_id, int):
            raise RuntimeError("Chatwoot nao retornou o identificador da conversa")
        with closing(sqlite3.connect(db_path)) as db, db:
            ensure_sync_tables(db)
            db.execute(
                "INSERT OR IGNORE INTO central_conversations (central_conversation_id, central_client_id, chatwoot_conversation_id, source_id) VALUES (?, ?, ?, ?)",
                (message["central_conversation_id"], message["central_client_id"], conversation_id, source_id),
            )
        conversation = (conversation_id, source_id)

    conversation_id, source_id = conversation
    with closing(sqlite3.connect(db_path)) as db, db:
        ensure_sync_tables(db)
        db.execute(
            "INSERT OR IGNORE INTO forwarded_messages (central_message_id, central_conversation_id, status) VALUES (?, ?, 'PENDENTE')",
            (message["central_message_id"], message["central_conversation_id"]),
        )
    result = await chatwoot_public_request(
        client,
        "POST",
        root + "/contacts/" + quote(source_id, safe="")
        + "/conversations/" + str(conversation_id) + "/messages",
        {"content": message["content"], "echo_id": message["central_message_id"]},
    )
    message_id = result.get("id")
    with closing(sqlite3.connect(db_path)) as db, db:
        ensure_sync_tables(db)
        db.execute(
            "UPDATE forwarded_messages SET chatwoot_message_id = ?, status = 'CONFIRMADO' WHERE central_message_id = ?",
            (message_id if isinstance(message_id, int) else None, message["central_message_id"]),
        )
    return "forwarded"


def pending_inbound_messages() -> list[dict[str, str]]:
    cutoff = datetime.now(UTC) - timedelta(days=14)
    # A ponte e o classificador rodam em tarefas independentes.
    outbound = aliased(Mensagem)
    follows_campaign = select(outbound.id).where(
        outbound.conversa_id == Mensagem.conversa_id,
        outbound.direcao == "SAIDA",
        outbound.modo == "WHATSAPP_WEB",
        outbound.campanha_id.is_not(None),
        outbound.status_envio != "FALHA",
        outbound.created_at <= Mensagem.created_at,
    ).exists()
    triage_finished = select(ClassificacaoIA.id).where(
        ClassificacaoIA.conversa_id == Conversa.id,
    ).exists()
    with SessionLocal() as session:
        rows = session.execute(
            select(Mensagem, Conversa, Cliente)
            .join(Conversa, Mensagem.conversa_id == Conversa.id)
            .join(Cliente, Conversa.cliente_id == Cliente.id)
            .where(
                Mensagem.direcao == "ENTRADA",
                Mensagem.modo == "WHATSAPP_WEB",
                Mensagem.created_at >= cutoff,
                or_(
                    ~follows_campaign,
                    and_(
                        Conversa.estado.not_in((
                            ConversationState.FINALIZADO, ConversationState.NAO_CONTATAR,
                        )),
                        or_(
                            triage_finished,
                            Conversa.estado.in_((
                                ConversationState.AGUARDANDO_HUMANO,
                                ConversationState.ATENDIMENTO_HUMANO,
                            )),
                        ),
                    ),
                ),
                Cliente.ativo.is_(True),
                Cliente.homologacao.is_(True),
                Cliente.autorizado_mensagens_teste.is_(True),
                Cliente.bloqueado.is_(False),
            )
            .order_by(Mensagem.created_at.asc())
            .limit(200)
        ).all()
        return [
            {
                "central_message_id": str(message.id),
                "central_conversation_id": str(conversation.id),
                "central_client_id": str(client.id),
                "name": client.nome,
                "phone_number": client.telefone_e164,
                "content": message.conteudo,
            }
            for message, conversation, client in rows
        ]


def pending_campaign_messages() -> list[dict[str, str]]:
    """Return real campaign messages whose contents help explain a reply."""
    cutoff = datetime.now(UTC) - timedelta(days=14)
    successful_statuses = {"ACEITO_API", "ENVIADO", "ENTREGUE", "LIDO"}
    with SessionLocal() as session:
        rows = session.execute(
            select(Mensagem, Conversa, Campanha)
            .join(Conversa, Mensagem.conversa_id == Conversa.id)
            .join(Campanha, Mensagem.campanha_id == Campanha.id)
            .where(
                Mensagem.direcao == "SAIDA",
                Mensagem.modo == "WHATSAPP_WEB",
                Mensagem.status_envio.in_(successful_statuses),
                Mensagem.created_at >= cutoff,
            )
            .order_by(Mensagem.created_at.asc())
            .limit(200)
        ).all()
        return [
            {
                "central_message_id": str(message.id),
                "central_conversation_id": str(conversation.id),
                "campaign_name": campaign.nome,
                "content": message.conteudo,
                "status": message.status_envio,
                "created_at": message.created_at.astimezone(UTC).isoformat(),
            }
            for message, conversation, campaign in rows
        ]


async def sync_inbound_messages() -> int:
    settings = get_settings()
    direct_api_ready = bool(settings.chatwoot_public_url and settings.chatwoot_inbox_identifier)
    if not settings.chatwoot_bridge_enabled or not (direct_api_ready or settings.chatwoot_bridge_token):
        return 0
    messages = pending_inbound_messages()
    if not messages:
        return 0
    forwarded = 0
    async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
        for message in messages:
            try:
                if direct_api_ready:
                    result_status = await forward_to_remote_chatwoot(message, client)
                else:
                    response = await client.post(
                        settings.chatwoot_bridge_url.rstrip("/") + "/internal/messages",
                        headers={"Authorization": f"Bearer {settings.chatwoot_bridge_token}"},
                        json=message,
                    )
                    response.raise_for_status()
                    result_status = response.json().get("status")
                if result_status in {"forwarded", "duplicate"}:
                    forwarded += 1
                elif result_status == "incerto":
                    logger.warning("Chatwoot: resultado incerto de uma mensagem; nao reenviar automaticamente")
            except Exception:  # noqa: BLE001 - nao registrar URL, corpo ou dados pessoais
                logger.warning("Chatwoot: sincronizacao de entrada pendente; verificar acesso e caixa API")
    return forwarded


async def chatwoot_application_request(
    client: httpx.AsyncClient,
    method: str,
    url: str,
    token: str,
    payload: dict | None = None,
) -> object:
    try:
        response = await client.request(
            method,
            url,
            json=payload,
            headers={"api_access_token": token},
        )
        response.raise_for_status()
        return response.json() if response.content else {}
    except Exception as exc:  # token e dados de conversa nao vao para logs
        raise RuntimeError("API autenticada do Chatwoot indisponivel") from exc


async def sync_chatwoot_campaign_context() -> int:
    """Add real campaign messages as private notes to mapped Chatwoot threads."""
    settings = get_settings()
    if (
        not settings.chatwoot_bridge_enabled
        or not settings.chatwoot_public_url
        or not settings.chatwoot_api_token
        or not settings.chatwoot_account_id
    ):
        return 0
    account_id = settings.chatwoot_account_id
    if not isinstance(account_id, str) or not account_id.isdecimal():
        logger.warning("Chatwoot: conta invalida; contexto de campanha nao sincronizado")
        return 0

    messages = pending_campaign_messages()
    if not messages:
        return 0
    db_path = sync_db_path()
    with closing(sqlite3.connect(db_path)) as db, db:
        ensure_sync_tables(db)
        mappings = {
            row[0]: row[1]
            for row in db.execute(
                "SELECT central_conversation_id, chatwoot_conversation_id FROM central_conversations"
            )
        }
        forwarded = {
            row[0]: row[1]
            for row in db.execute(
                "SELECT central_message_id, status FROM forwarded_messages"
            )
        }

    count = 0
    base_url = settings.chatwoot_public_url.rstrip("/")
    async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
        for message in messages:
            central_message_id = message["central_message_id"]
            chatwoot_conversation_id = mappings.get(message["central_conversation_id"])
            if not chatwoot_conversation_id:
                continue
            existing_status = forwarded.get(central_message_id)
            if existing_status == "CONFIRMADO":
                continue
            if existing_status:
                logger.warning("Chatwoot: nota de campanha com resultado incerto; nao duplicar")
                continue

            with closing(sqlite3.connect(db_path)) as db, db:
                ensure_sync_tables(db)
                inserted = db.execute(
                    "INSERT OR IGNORE INTO forwarded_messages "
                    "(central_message_id, central_conversation_id, status) "
                    "VALUES (?, ?, 'PENDENTE')",
                    (central_message_id, message["central_conversation_id"]),
                ).rowcount
            if not inserted:
                continue

            status = message["status"]
            delivery_note = (
                "aceita pela API; entrega ainda não confirmada"
                if status == "ACEITO_API"
                else status.lower()
            )
            note = (
                "Oferta de campanha enviada pela Central via WhatsApp.\n"
                f"Campanha: {message['campaign_name']}\n"
                f"Status registrado na Central: {delivery_note}\n"
                f"Data: {message['created_at']}\n\n"
                "Mensagem enviada:\n"
                f"{message['content']}"
            )
            try:
                result = await chatwoot_application_request(
                    client,
                    "POST",
                    f"{base_url}/api/v1/accounts/{account_id}/conversations/{chatwoot_conversation_id}/messages",
                    settings.chatwoot_api_token,
                    {"content": note, "message_type": "outgoing", "private": True},
                )
            except Exception:  # noqa: BLE001 - token e conteúdo comercial nao vao para logs
                logger.warning("Chatwoot: nota de contexto de campanha pendente")
                continue

            chatwoot_message_id = result.get("id") if isinstance(result, dict) else None
            with closing(sqlite3.connect(db_path)) as db, db:
                ensure_sync_tables(db)
                db.execute(
                    "UPDATE forwarded_messages SET chatwoot_message_id = ?, status = 'CONFIRMADO' "
                    "WHERE central_message_id = ?",
                    (
                        chatwoot_message_id if isinstance(chatwoot_message_id, int) else None,
                        central_message_id,
                    ),
                )
            count += 1
    return count


def _chatwoot_label_names(response: object) -> list[str]:
    values: object = response
    if isinstance(response, dict):
        values = response.get("payload", response.get("labels", []))
        if isinstance(values, dict):
            values = values.get("labels", values.get("payload", []))
    if not isinstance(values, list):
        return []
    return [
        value if isinstance(value, str) else value.get("title", value.get("name"))
        for value in values
        if isinstance(value, str)
        or (isinstance(value, dict) and isinstance(value.get("title", value.get("name")), str))
    ]


def _latest_classifications() -> list[tuple[str, str, str]]:
    with SessionLocal() as session:
        rows = session.execute(
            select(ClassificacaoIA, Conversa)
            .join(Conversa, ClassificacaoIA.conversa_id == Conversa.id)
            .order_by(ClassificacaoIA.created_at.desc())
            .limit(1000)
        ).all()
        latest: dict[str, tuple[str, str, str]] = {}
        for classification, conversation in rows:
            conversation_id = str(conversation.id)
            if conversation_id in latest:
                continue
            revision = session.scalar(
                select(ClassificacaoRevisao)
                .where(ClassificacaoRevisao.classificacao_id == classification.id)
                .order_by(ClassificacaoRevisao.created_at.desc())
                .limit(1)
            )
            category = (
                "SOLICITOU_HUMANO"
                if revision and revision.encaminhar_humano
                else revision.categoria_corrigida
                if revision
                else classification.categoria
            )
            latest[conversation_id] = (
                conversation_id,
                str(classification.id),
                category,
            )
        return list(latest.values())


def _classification_sync_key(classification_id: str, category: str) -> str:
    if category == "SEM_INTERESSE":
        return f"resolved-sem-interesse:{classification_id}"
    return f"lowercase-labels-v1:{classification_id}"


async def sync_chatwoot_classifications() -> int:
    """Apply the Central's latest reviewed category to its mapped Chatwoot thread."""
    settings = get_settings()
    if (
        not settings.chatwoot_bridge_enabled
        or not settings.chatwoot_public_url
        or not settings.chatwoot_api_token
        or not settings.chatwoot_account_id
    ):
        return 0

    classification_labels = {
        "INTERESSADO": "interessado",
        "SOLICITOU_HUMANO": "solicitou_humano",
        "SEM_INTERESSE": "sem_interesse",
        "NAO_CONTATAR": "nao_contatar",
        "INDEFINIDO": "indefinido",
    }
    managed_labels = set(classification_labels.values()) | {
        "INTERESSADO",
        "SOLICITOU_HUMANO",
        "SEM_INTERESSE",
        "NAO_CONTATAR",
        "INDEFINIDO",
        "REVISAR",
    }
    sent = 0
    base_url = settings.chatwoot_public_url.rstrip("/")
    account_id = settings.chatwoot_account_id
    team_id = settings.chatwoot_routing_team_id or None
    token = settings.chatwoot_api_token
    if (
        not isinstance(account_id, str)
        or not account_id.isdecimal()
        or (team_id is not None and not team_id.isdecimal())
    ):
        logger.warning("Chatwoot: conta ou equipe de roteamento invalida; classificacoes nao sincronizadas")
        return 0
    with closing(sqlite3.connect(sync_db_path())) as db, db:
        ensure_sync_tables(db)
        mappings = {
            row[0]: row[1]
            for row in db.execute(
                "SELECT central_conversation_id, chatwoot_conversation_id FROM central_conversations"
            )
        }
        synced = {
            row[0]: row[1]
            for row in db.execute(
                "SELECT central_conversation_id, classification_id FROM classification_sync WHERE status = 'CONFIRMADO'"
            )
        }

    classifications = [
        item
        for item in _latest_classifications()
        if item[0] in mappings
        and synced.get(item[0]) != _classification_sync_key(item[1], item[2])
    ]
    if not classifications:
        return 0

    async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
        for central_id, classification_id, category in classifications:
            chatwoot_id = mappings[central_id]
            label = classification_labels.get(category, "indefinido")
            url = (
                f"{base_url}/api/v1/accounts/{account_id}/conversations/{chatwoot_id}"
            )
            try:
                current = await chatwoot_application_request(
                    client, "GET", url + "/labels", token
                )
                current_labels = _chatwoot_label_names(current)
                labels = [name for name in current_labels if name not in managed_labels]
                labels.append(label)
                await chatwoot_application_request(
                    client, "POST", url + "/labels", token, {"labels": labels}
                )
                if category == "SEM_INTERESSE":
                    await chatwoot_application_request(
                        client, "POST", url + "/toggle_status", token, {"status": "resolved"}
                    )
                if category in {"INTERESSADO", "SOLICITOU_HUMANO"} and team_id:
                    await chatwoot_application_request(
                        client,
                        "POST",
                        url + "/assignments",
                        token,
                        {"team_id": int(team_id)},
                    )
            except Exception:  # noqa: BLE001 - payloads, IDs e credenciais nao vao para logs
                logger.warning("Chatwoot: classificacao pendente de sincronizacao")
                continue

            with closing(sqlite3.connect(sync_db_path())) as db, db:
                ensure_sync_tables(db)
                db.execute(
                    "INSERT INTO classification_sync (central_conversation_id, classification_id, status, updated_at) "
                    "VALUES (?, ?, 'CONFIRMADO', ?) ON CONFLICT(central_conversation_id) DO UPDATE SET "
                    "classification_id = excluded.classification_id, status = excluded.status, updated_at = excluded.updated_at",
                    (
                        central_id,
                        _classification_sync_key(classification_id, category),
                        datetime.now(UTC).isoformat(),
                    ),
                )
            sent += 1
    return sent


def central_conversation_for_chatwoot(chatwoot_conversation_id: int) -> str | None:
    """Resolve only conversations previously created by the Central sync."""
    with closing(sqlite3.connect(sync_db_path())) as db:
        ensure_sync_tables(db)
        row = db.execute(
            "SELECT central_conversation_id FROM central_conversations WHERE chatwoot_conversation_id = ?",
            (chatwoot_conversation_id,),
        ).fetchone()
    return row[0] if row else None


async def send_chatwoot_reply(event: dict) -> str:
    """Deliver one explicit, public Chatwoot agent reply to its mapped customer."""
    from ..api.security import SessionContext
    from ..repositories.whatsapp import WhatsAppRepository
    from .whatsapp import ChannelError, _deliver, channel_mode, enabled

    payload = event.get("payload")
    if not isinstance(payload, dict):
        return "ignorado"
    try:
        received_at = datetime.fromisoformat(str(event.get("received_at")))
        if received_at.tzinfo is None:
            received_at = received_at.replace(tzinfo=UTC)
    except ValueError:
        return "expirado"
    if received_at < datetime.now(UTC) - timedelta(minutes=5):
        # Never replay old queued Chatwoot replies as real WhatsApp sends.
        return "expirado"
    conversation_data = payload.get("conversation") or {}
    sender_data = payload.get("sender")
    chatwoot_conversation_id = event.get("conversation_id") or conversation_data.get("id")
    message_id = event.get("message_id") or payload.get("id")
    inbox_id = event.get("inbox_id") or (payload.get("inbox") or {}).get("id")
    content = payload.get("content")
    if (
        payload.get("event") != "message_created"
        or payload.get("message_type") != "outgoing"
        or payload.get("private") is True
        or (
            isinstance(sender_data, dict)
            and sender_data.get("type") not in (None, "user")
        )
        or not isinstance(chatwoot_conversation_id, int)
        or not isinstance(message_id, int)
        or not isinstance(inbox_id, int)
        or not isinstance(content, str)
        or not content.strip()
        or len(content) > 4096
    ):
        return "ignorado"

    central_id = central_conversation_for_chatwoot(chatwoot_conversation_id)
    if not central_id:
        logger.warning("Chatwoot: resposta ignorada; conversa sem vinculo Central")
        return "ignorado"
    try:
        conversation_uuid = uuid.UUID(central_id)
    except (ValueError, TypeError, AttributeError):
        logger.warning("Chatwoot: resposta ignorada; vinculo de conversa invalido")
        return "ignorado"

    settings = get_settings()
    if (
        settings.whatsapp_provider != "WHATSAPP_WEB"
        or not settings.whatsapp_current_db_test_send_enabled
        or not settings.whatsapp_external_send_enabled
        or settings.whatsapp_first_contact_message is not None
    ):
        logger.warning("Chatwoot: resposta pendente; envio individual WhatsApp nao habilitado")
        return "ignorado"

    key = f"chatwoot:{inbox_id}:{message_id}"
    with SessionLocal() as session:
        repo = WhatsAppRepository(session)
        existing = repo.delivery(key)
        if existing is not None:
            return "ja_processado"
        try:
            enabled(settings, repo, allow_local_homologation_test=True)
        except ChannelError:
            logger.warning("Chatwoot: resposta ignorada; canal WhatsApp bloqueado")
            return "ignorado"
        conversation = repo.locked_conversation(conversation_uuid)
        if conversation is None or conversation.estado in {"FINALIZADO", "NAO_CONTATAR", "SEM_INTERESSE"}:
            logger.warning("Chatwoot: resposta ignorada; atendimento encerrado")
            return "ignorado"
        client = session.get(Cliente, conversation.cliente_id)
        if (
            client is None
            or not client.ativo
            or not client.homologacao
            or not client.autorizado_mensagens_teste
            or client.bloqueado
            or not repo.is_authorized_test_recipient(client.telefone_e164)
        ):
            logger.warning("Chatwoot: resposta ignorada; cliente sem autorizacao ativa")
            return "ignorado"
        last_inbound = repo.channel_last_incoming(conversation.id, channel_mode("WHATSAPP_WEB"))
        if last_inbound is None or last_inbound.ocorrido_em < datetime.now(UTC) - timedelta(hours=24):
            logger.warning("Chatwoot: resposta ignorada; janela de atendimento encerrada")
            return "ignorado"
        if repo.uncertain_delivery(conversation.id):
            logger.warning("Chatwoot: resposta ignorada; envio anterior precisa de conciliacao")
            return "ignorado"
        context = SessionContext(
            user_id=None, username="chatwoot", name="Agente Chatwoot", role="ADMINISTRADOR"
        )
        try:
            await _deliver(
                session,
                settings,
                context,
                conversation,
                client.telefone_e164,
                key,
                f"chatwoot-out:{inbox_id}:{message_id}",
                content.strip(),
            )
        except ChannelError:
            # _deliver records failures/uncertain outcomes durably; the event
            # key prevents an automatic second WhatsApp send.
            logger.warning("Chatwoot: resposta nao enviada; conferir historico WhatsApp na Central")
            return "falha_registrada"
    return "enviado"


def sync_chatwoot_resolution(event: dict) -> str:
    """Finalize the mapped Central atendimento after Chatwoot resolves it."""
    payload = event.get("payload")
    if not isinstance(payload, dict) or payload.get("event") != "conversation_status_changed":
        return "ignorado"
    if payload.get("status") != "resolved":
        return "ignorado"
    chatwoot_conversation_id = event.get("conversation_id") or payload.get("id")
    if not isinstance(chatwoot_conversation_id, int):
        return "ignorado"
    central_id = central_conversation_for_chatwoot(chatwoot_conversation_id)
    if not central_id or event.get("central_conversation_id") not in (None, central_id):
        return "ignorado"
    try:
        conversation_uuid = uuid.UUID(central_id)
    except (ValueError, TypeError, AttributeError):
        return "ignorado"

    with SessionLocal() as session:
        conversation = session.scalar(
            select(Conversa).where(Conversa.id == conversation_uuid).with_for_update()
        )
        if conversation is None or conversation.estado == ConversationState.NAO_CONTATAR.value:
            return "ignorado"
        if conversation.estado == ConversationState.FINALIZADO.value:
            return "ja_finalizado"
        try:
            conversation.estado = transition(
                ConversationState(conversation.estado), ConversationState.FINALIZADO
            ).value
        except (ValueError, KeyError):
            return "ignorado"

        finalized_at = datetime.now(UTC)
        open_assignments = session.scalars(
            select(Atendimento)
            .where(
                Atendimento.conversa_id == conversation_uuid,
                Atendimento.finalizado_em.is_(None),
            )
            .with_for_update()
        )
        for assignment in open_assignments:
            assignment.finalizado_em = finalized_at
        session.add(
            HistoricoEvento(
                conversa_id=conversation_uuid,
                evento="ATENDIMENTO_FINALIZADO",
                origem="CHATWOOT",
                detalhes=f"chatwoot_conversation_id={chatwoot_conversation_id}",
            )
        )
        session.commit()
    return "finalizado"


def sync_chatwoot_assignee_to_central(
    central_conversation_id: str, seller_id: uuid.UUID, chatwoot_agent_id: int
) -> bool:
    """Mirror a Chatwoot team auto-assignment to a matching Central seller."""
    try:
        conversation_uuid = uuid.UUID(central_conversation_id)
    except (ValueError, TypeError, AttributeError):
        return False
    actionable_states = {
        ConversationState.INTERESSE_DETECTADO.value,
        ConversationState.AGUARDANDO_HUMANO.value,
    }
    with SessionLocal() as session:
        conversation = session.scalar(
            select(Conversa).where(Conversa.id == conversation_uuid).with_for_update()
        )
        if (
            conversation is None
            or conversation.estado not in actionable_states
            or conversation.vendedor_id is not None
        ):
            return False
        seller = session.scalar(
            select(Usuario).where(
                Usuario.id == seller_id,
                Usuario.ativo.is_(True),
                Usuario.tipo_usuario == "VENDEDOR",
            )
        )
        if seller is None:
            return False
        conversation.vendedor_id = seller.id
        session.add(
            HistoricoEvento(
                conversa_id=conversation.id,
                evento="ATENDIMENTO_AUTOATRIBUIDO_CHATWOOT",
                origem="CHATWOOT",
                responsavel_id=seller.id,
                detalhes=f"chatwoot_agent_id={chatwoot_agent_id}",
            )
        )
        session.commit()
    return True


async def sync_chatwoot_replies() -> int:
    settings = get_settings()
    if not settings.chatwoot_bridge_enabled or not settings.chatwoot_bridge_token:
        return 0
    base_url = settings.chatwoot_bridge_url.rstrip("/")
    headers = {"Authorization": f"Bearer {settings.chatwoot_bridge_token}"}
    processed = 0
    async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
        try:
            response = await client.get(base_url + "/internal/events?limit=50", headers=headers)
            response.raise_for_status()
            events = response.json().get("events", [])
        except Exception:  # noqa: BLE001 - nao registrar URLs, tokens ou payloads
            logger.warning("Chatwoot: fila de respostas indisponivel")
            return 0
        ack_ids: list[int] = []
        for event in events if isinstance(events, list) else []:
            if not isinstance(event, dict) or not isinstance(event.get("id"), int):
                continue
            try:
                payload = event.get("payload")
                if isinstance(payload, dict) and payload.get("event") == "conversation_status_changed":
                    sync_chatwoot_resolution(event)
                else:
                    await send_chatwoot_reply(event)
                ack_ids.append(event["id"])
                processed += 1
            except Exception:  # noqa: BLE001 - mensagem e identificadores nao vao para logs
                logger.warning("Chatwoot: resposta pendente; erro interno no encaminhamento")
        if ack_ids:
            try:
                ack = await client.post(
                    base_url + "/internal/events/ack",
                    headers=headers,
                    json={"event_ids": ack_ids},
                )
                ack.raise_for_status()
            except Exception:  # noqa: BLE001 - entrega ja protegida pela chave idempotente
                logger.warning("Chatwoot: confirmacao da fila pendente; duplicidade de envio bloqueada")
    return processed


async def sync_chatwoot_conversation_statuses() -> int:
    """Poll mapped active conversations and mirror Chatwoot resolutions."""
    global _last_chatwoot_status_poll

    settings = get_settings()
    if (
        not settings.chatwoot_bridge_enabled
        or not settings.chatwoot_public_url
        or not settings.chatwoot_api_token
        or not settings.chatwoot_account_id
        or not settings.chatwoot_account_id.isdecimal()
    ):
        return 0

    now = asyncio.get_running_loop().time()
    if now - _last_chatwoot_status_poll < _CHATWOOT_STATUS_POLL_INTERVAL_SECONDS:
        return 0
    _last_chatwoot_status_poll = now

    with SessionLocal() as session:
        active_ids = [
            str(conversation_id)
            for conversation_id in session.scalars(
                select(Conversa.id).where(
                    Conversa.estado.not_in(
                        ["FINALIZADO", "NAO_CONTATAR", "SEM_INTERESSE"]
                    )
                )
            )
        ]
    if not active_ids:
        return 0

    with closing(sqlite3.connect(sync_db_path())) as db:
        ensure_sync_tables(db)
        mappings = db.execute(
            "SELECT central_conversation_id, chatwoot_conversation_id "
            "FROM central_conversations",
        ).fetchall()
    active_id_set = set(active_ids)
    mappings = [row for row in mappings if row[0] in active_id_set]
    if not mappings:
        return 0

    base_url = settings.chatwoot_public_url.rstrip("/")
    account_id = settings.chatwoot_account_id
    checked = 0
    async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
        with SessionLocal() as session:
            seller_by_email = {
                seller.email.strip().casefold(): seller.id
                for seller in session.scalars(
                    select(Usuario).where(
                        Usuario.ativo.is_(True), Usuario.tipo_usuario == "VENDEDOR",
                        Usuario.email.is_not(None),
                    )
                )
            }
        agent_email_by_id: dict[int, str] = {}
        if seller_by_email:
            try:
                agents_result = await chatwoot_application_request(
                    client,
                    "GET",
                    f"{base_url}/api/v1/accounts/{account_id}/agents",
                    settings.chatwoot_api_token,
                )
                agents = agents_result
                if isinstance(agents_result, dict):
                    agents = next(
                        (
                            agents_result[key]
                            for key in ("payload", "data", "agents")
                            if isinstance(agents_result.get(key), list)
                        ),
                        [],
                    )
                if isinstance(agents, list):
                    agent_email_by_id = {
                        agent["id"]: agent["email"].strip().casefold()
                        for agent in agents
                        if isinstance(agent, dict)
                        and isinstance(agent.get("id"), int)
                        and isinstance(agent.get("email"), str)
                    }
            except Exception:  # noqa: BLE001 - token e URL nao vao para logs
                logger.warning("Chatwoot: agentes indisponiveis para sincronizar atribuicao")
        for central_id, chatwoot_id in mappings:
            url = f"{base_url}/api/v1/accounts/{account_id}/conversations/{chatwoot_id}"
            try:
                result = await chatwoot_application_request(
                    client, "GET", url, settings.chatwoot_api_token
                )
            except Exception:  # noqa: BLE001 - credenciais e IDs nao vao para logs
                logger.warning("Chatwoot: status da conversa pendente de sincronizacao")
                continue
            if not isinstance(result, dict):
                continue
            conversation_data = result.get("data")
            if isinstance(conversation_data, dict):
                result = conversation_data
            metadata = result.get("meta") or {}
            assignee = metadata.get("assignee") if isinstance(metadata, dict) else None
            if isinstance(assignee, dict) and isinstance(assignee.get("id"), int):
                agent_id = assignee["id"]
                agent_email = assignee.get("email")
                if not isinstance(agent_email, str):
                    agent_email = agent_email_by_id.get(agent_id)
                seller_id = (
                    seller_by_email.get(agent_email.strip().casefold())
                    if isinstance(agent_email, str)
                    else None
                )
                if seller_id:
                    sync_chatwoot_assignee_to_central(central_id, seller_id, agent_id)
            if result.get("status") != "resolved":
                continue
            outcome = sync_chatwoot_resolution(
                {
                    "conversation_id": chatwoot_id,
                    "central_conversation_id": central_id,
                    "payload": {
                        "event": "conversation_status_changed",
                        "id": chatwoot_id,
                        "status": "resolved",
                    },
                }
            )
            if outcome == "finalizado":
                checked += 1
    return checked


async def worker() -> None:
    while True:
        try:
            settings = get_settings()
            direct_api_ready = bool(settings.chatwoot_public_url and settings.chatwoot_inbox_identifier)
            if not settings.chatwoot_bridge_enabled or not (direct_api_ready or settings.chatwoot_bridge_token):
                await asyncio.sleep(5)
                continue
            await sync_inbound_messages()
            await sync_chatwoot_campaign_context()
            await sync_chatwoot_classifications()
            await sync_chatwoot_replies()
            await sync_chatwoot_conversation_statuses()
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - payloads e dados do cliente nao vao para logs
            logger.warning("Chatwoot: sincronizacao pausada; verificar estado dos servicos")
            await asyncio.sleep(10)
