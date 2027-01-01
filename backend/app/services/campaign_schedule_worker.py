"""Executa lotes persistidos sem repetir tentativas externas após interrupções."""

import asyncio
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..api.security import SessionContext
from ..config import Settings, get_settings
from ..core.enums import CampaignStatus
from ..db.session import SessionLocal
from ..models import (
    Campanha,
    CampanhaAgendamento,
    CampanhaAgendamentoDestinatario,
    CampanhaDestinatario,
    CampanhaImagem,
    Cliente,
    Conversa,
    Mensagem,
    Usuario,
)
from ..repositories.whatsapp import WhatsAppRepository
from .campaign_lifecycle import campaign_block_reason, local_today
from .pendencias_promocionais import campaign_simulation_block_reason
from .whatsapp import ChannelError, audit, first_contact, send_additional_campaign_image
from .whatsapp_web_control import control_web_session

logger = logging.getLogger(__name__)
BATCH_SIZE = 3
BATCH_INTERVAL = timedelta(minutes=2)
STALE_AFTER = timedelta(minutes=5)


def automatic_send_enabled(settings: Settings) -> bool:
    return bool(
        settings.whatsapp_campaign_send_enabled
        and settings.whatsapp_provider == "WHATSAPP_WEB"
        and settings.whatsapp_enabled
        and settings.whatsapp_web_enabled
        and settings.whatsapp_external_send_enabled
        and settings.whatsapp_live_authorized
        and settings.whatsapp_external_backup_verified
        and settings.whatsapp_current_db_test_send_enabled
    )


def _finish_if_done(session: Session, schedule: CampanhaAgendamento) -> None:
    unfinished = session.scalar(select(CampanhaAgendamentoDestinatario.id).where(
        CampanhaAgendamentoDestinatario.agendamento_id == schedule.id,
        CampanhaAgendamentoDestinatario.status.in_(("PENDENTE", "PROCESSANDO")),
    ).limit(1))
    if unfinished is not None:
        return
    schedule.status = "CONCLUIDO"
    schedule.proximo_lote_em = None
    for campaign_id in {schedule.campanha_1_id, schedule.campanha_2_id, schedule.campanha_3_id}:
        campaign = session.get(Campanha, campaign_id)
        if campaign is not None:
            campaign.status = CampaignStatus.ENCERRADA.value


def claim_due_batch(session: Session, now: datetime) -> list[uuid.UUID]:
    stale = list(session.scalars(select(CampanhaAgendamentoDestinatario).where(
        CampanhaAgendamentoDestinatario.status == "PROCESSANDO",
        CampanhaAgendamentoDestinatario.updated_at < now - STALE_AFTER,
    ).with_for_update(skip_locked=True)))
    for row in stale:
        row.status = "INCERTO"
        row.motivo = "Processamento interrompido; verificar histórico antes de reenviar"
    schedule = session.scalar(select(CampanhaAgendamento).where(
        CampanhaAgendamento.status == "ATIVO",
        CampanhaAgendamento.proximo_lote_em <= now,
    ).order_by(CampanhaAgendamento.proximo_lote_em, CampanhaAgendamento.id).with_for_update(skip_locked=True).limit(1))
    if schedule is None:
        session.commit()
        return []
    campaign = session.get(Campanha, schedule.campanha_1_id)
    block_reason = campaign_block_reason(campaign, local_today(now)) if campaign is not None else "Campanha indisponível"
    if block_reason == "Campanha ainda não iniciou":
        schedule.proximo_lote_em = now + BATCH_INTERVAL
        session.commit()
        return []
    if block_reason is not None:
        for pending in session.scalars(select(CampanhaAgendamentoDestinatario).where(
            CampanhaAgendamentoDestinatario.agendamento_id == schedule.id,
            CampanhaAgendamentoDestinatario.status == "PENDENTE",
        )):
            pending.status = "CANCELADO"
            pending.motivo = block_reason
        schedule.status = "CONCLUIDO"
        schedule.proximo_lote_em = None
        session.commit()
        return []
    processing = session.scalar(select(CampanhaAgendamentoDestinatario.id).where(
        CampanhaAgendamentoDestinatario.agendamento_id == schedule.id,
        CampanhaAgendamentoDestinatario.status == "PROCESSANDO",
    ).limit(1))
    if processing is not None:
        session.commit()
        return []
    rows = list(session.scalars(select(CampanhaAgendamentoDestinatario).where(
        CampanhaAgendamentoDestinatario.agendamento_id == schedule.id,
        CampanhaAgendamentoDestinatario.status == "PENDENTE",
    ).order_by(CampanhaAgendamentoDestinatario.posicao).limit(BATCH_SIZE).with_for_update(skip_locked=True)))
    if not rows:
        _finish_if_done(session, schedule)
        session.commit()
        return []
    for row in rows:
        row.status = "PROCESSANDO"
    schedule.proximo_lote_em = now + BATCH_INTERVAL
    ids = [row.id for row in rows]
    session.commit()
    return ids


def release_unattempted_batch(session: Session, ids: list[uuid.UUID], now: datetime) -> None:
    rows = list(session.scalars(select(CampanhaAgendamentoDestinatario).where(
        CampanhaAgendamentoDestinatario.id.in_(ids),
        CampanhaAgendamentoDestinatario.status == "PROCESSANDO",
    ).with_for_update()))
    if rows:
        schedule = session.get(CampanhaAgendamento, rows[0].agendamento_id)
        if schedule is not None and schedule.status == "ATIVO":
            for row in rows:
                row.status = "PENDENTE"
            schedule.proximo_lote_em = now + BATCH_INTERVAL
        else:
            for row in rows:
                row.status = "CANCELADO"
    session.commit()


async def send_scheduled_recipient(session: Session, settings: Settings, row_id: uuid.UUID) -> None:
    row = session.scalar(select(CampanhaAgendamentoDestinatario).where(
        CampanhaAgendamentoDestinatario.id == row_id,
    ).with_for_update())
    if row is None or row.status != "PROCESSANDO":
        return
    schedule = session.get(CampanhaAgendamento, row.agendamento_id)
    campaign = session.get(Campanha, row.campanha_id)
    client = session.get(Cliente, row.cliente_id)
    owner = session.get(Usuario, schedule.responsavel_id) if schedule else None
    reason = None
    if schedule is None or schedule.status != "ATIVO" or campaign is None or not campaign.imagem_dados:
        reason = "Campanha ou agendamento indisponível"
    elif campaign_block_reason(campaign):
        reason = campaign_block_reason(campaign)
    elif owner is None or not owner.ativo or owner.excluido_em is not None:
        reason = "Vendedor indisponível"
    elif client is None or not client.autorizado_mensagens_teste:
        reason = "Autorização ausente"
    else:
        reason = campaign_simulation_block_reason(session, client)
    if reason:
        row.status = "IGNORADO"
        row.motivo = reason[:160]
        session.commit()
        return
    assert schedule is not None and campaign is not None and client is not None and owner is not None
    repo = WhatsAppRepository(session)
    repo.lock("client:" + client.telefone_e164)
    conversation = session.scalar(select(Conversa).where(
        Conversa.cliente_id == client.id,
        Conversa.estado != "FINALIZADO",
    ).order_by(Conversa.created_at.desc()).limit(1))
    if conversation is None:
        conversation = Conversa(cliente_id=client.id, estado="PROMOCAO_ENVIADA")
        session.add(conversation)
        session.flush()
    origin = f"simulacao:{campaign.id}:{client.id}"
    source = session.scalar(select(Mensagem).where(Mensagem.origem_id == origin))
    if source is None:
        source = Mensagem(
            conversa_id=conversation.id,
            origem_id=origin,
            direcao="SAIDA",
            conteudo=campaign.mensagem,
            modo="SIMULADA",
            status_envio="NAO_ENVIADA",
            campanha_id=campaign.id,
        )
        session.add(source)
        session.flush()
    recipient = session.scalar(select(CampanhaDestinatario).where(
        CampanhaDestinatario.campanha_id == campaign.id,
        CampanhaDestinatario.cliente_id == client.id,
    ))
    if recipient is None:
        recipient = CampanhaDestinatario(
            campanha_id=campaign.id,
            cliente_id=client.id,
            permitido_envio_teste=True,
            status_simulacao="SIMULADA",
            simulacao_realizada_em=datetime.now(UTC),
        )
        session.add(recipient)
    audit(session, conversation, "CAMPANHA_IMAGEM_LOTE_SIMULADO", str(owner.id))
    session.commit()
    session.refresh(schedule)
    if schedule.status != "ATIVO":
        row = session.get(CampanhaAgendamentoDestinatario, row_id)
        row.status = "CANCELADO"
        session.commit()
        return
    context = SessionContext(user_id=str(owner.id), username=owner.nome_usuario, name=owner.nome, role="VENDEDOR")
    try:
        await first_contact(session, settings, context, source.id, True, campaign_dispatch=True)
        extra_images = list(session.scalars(select(CampanhaImagem).where(
            CampanhaImagem.campanha_id == campaign.id,
        ).order_by(CampanhaImagem.posicao)))
        for extra in extra_images:
            current_schedule = session.get(CampanhaAgendamento, schedule.id)
            current_client = session.get(Cliente, client.id)
            if current_schedule is None or current_schedule.status != "ATIVO":
                raise ChannelError("agendamento interrompido durante o envio das fotos", 409)
            session.refresh(campaign)
            if campaign_block_reason(campaign):
                raise ChannelError("campanha fora da vigência antes da próxima foto", 409)
            if (current_client is None or not current_client.autorizado_mensagens_teste
                    or campaign_simulation_block_reason(session, current_client)):
                raise ChannelError("destinatário perdeu autorização antes da próxima imagem", 403)
            await send_additional_campaign_image(
                session, settings, context, source, current_client.telefone_e164,
                extra.posicao, extra.dados, extra.mime,
            )
    except ChannelError:
        session.rollback()
        repo = WhatsAppRepository(session)
        deliveries = [repo.delivery(f"primeiro:{source.id}")]
        deliveries.extend(repo.delivery(f"campanha-foto:{source.id}:{position}") for position in range(1, 4))
        row = session.get(CampanhaAgendamentoDestinatario, row_id)
        if any(delivery is not None and delivery.estado == "FALHA" for delivery in deliveries):
            row.status = "FALHA"
            row.motivo = "Falha em uma das fotos; verificar histórico"
        elif any(delivery is not None for delivery in deliveries):
            row.status = "INCERTO"
            row.motivo = "Envio parcial ou interrompido; verificar histórico antes de reenviar"
        else:
            row.status = "IGNORADO"
            row.motivo = "Envio bloqueado; revisar elegibilidade"
        session.commit()
        return
    row = session.get(CampanhaAgendamentoDestinatario, row_id)
    row.status = "SOLICITADO"
    recipient = session.get(CampanhaDestinatario, recipient.id)
    recipient.enviado_em = datetime.now(UTC)
    session.commit()


async def worker() -> None:
    while True:
        try:
            settings = get_settings()
            if not automatic_send_enabled(settings):
                await asyncio.sleep(5)
                continue
            connection = await control_web_session(settings, "status")
            if connection.get("estado") != "conectado":
                await asyncio.sleep(5)
                continue
            with SessionLocal() as session:
                ids = claim_due_batch(session, datetime.now(UTC))
            for position, row_id in enumerate(ids):
                connection = await control_web_session(settings, "status")
                if connection.get("estado") != "conectado":
                    with SessionLocal() as session:
                        release_unattempted_batch(session, ids[position:], datetime.now(UTC))
                    break
                with SessionLocal() as session:
                    await send_scheduled_recipient(session, settings, row_id)
            if ids:
                with SessionLocal() as session:
                    row = session.get(CampanhaAgendamentoDestinatario, ids[0])
                    if row is not None:
                        schedule = session.scalar(select(CampanhaAgendamento).where(
                            CampanhaAgendamento.id == row.agendamento_id,
                        ).with_for_update())
                        if schedule is not None and schedule.status == "ATIVO":
                            _finish_if_done(session, schedule)
                    session.commit()
            await asyncio.sleep(2 if ids else 5)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - não expor destinatário, imagem ou credenciais no log
            logger.warning("Campanhas em lotes: processamento pendente; verificar infraestrutura")
            await asyncio.sleep(5)
