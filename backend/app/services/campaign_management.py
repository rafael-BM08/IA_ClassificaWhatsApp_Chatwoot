"""Edição e arquivamento sem destruir a trilha de envios."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import (
    Campanha,
    CampanhaAgendamento,
    CampanhaAgendamentoDestinatario,
    CampanhaEvento,
    Mensagem,
)
from ..schemas.catalog import CampanhaUpdate
from .campaign_lifecycle import validate_window


class CampaignManagementError(ValueError):
    pass


def update_campaign(session: Session, campaign: Campanha, payload: CampanhaUpdate, actor_id: uuid.UUID | None) -> Campanha:
    if not payload.nome.strip():
        raise CampaignManagementError("nome da campanha obrigatório")
    try:
        validate_window(payload.inicio_em, payload.fim_em)
    except ValueError as exc:
        raise CampaignManagementError(str(exc)) from exc
    if campaign.excluida_em is not None:
        raise CampaignManagementError("campanha arquivada não pode ser editada")
    historical = session.scalar(select(Mensagem.id).where(Mensagem.campanha_id == campaign.id).limit(1)) is not None
    if payload.mensagem is not None and payload.mensagem != campaign.mensagem:
        if not payload.mensagem.strip():
            raise CampaignManagementError("mensagem da campanha obrigatória")
        if historical or campaign.envio_automatico:
            raise CampaignManagementError("conteúdo da campanha com histórico não pode ser alterado")
        campaign.mensagem = payload.mensagem.strip()
    campaign.nome = payload.nome.strip()
    campaign.descricao = payload.descricao.strip() if payload.descricao else None
    campaign.inicio_em = payload.inicio_em
    campaign.fim_em = payload.fim_em
    session.add(CampanhaEvento(campanha_id=campaign.id, responsavel_id=actor_id, evento="EDITADA"))
    session.commit()
    session.refresh(campaign)
    return campaign


def archive_campaign(session: Session, campaign: Campanha, actor_id: uuid.UUID | None) -> None:
    if campaign.excluida_em is not None:
        return
    campaign.excluida_em = datetime.now(UTC)
    schedules = list(session.scalars(select(CampanhaAgendamento).where(
        (CampanhaAgendamento.campanha_1_id == campaign.id)
        | (CampanhaAgendamento.campanha_2_id == campaign.id)
        | (CampanhaAgendamento.campanha_3_id == campaign.id),
        CampanhaAgendamento.status == "ATIVO",
    ).with_for_update()))
    for schedule in schedules:
        schedule.status = "PARADO"
        schedule.proximo_lote_em = None
        for row in session.scalars(select(CampanhaAgendamentoDestinatario).where(
            CampanhaAgendamentoDestinatario.agendamento_id == schedule.id,
            CampanhaAgendamentoDestinatario.status == "PENDENTE",
        )):
            row.status = "CANCELADO"
            row.motivo = "Campanha arquivada"
    session.add(CampanhaEvento(campanha_id=campaign.id, responsavel_id=actor_id, evento="ARQUIVADA"))
    session.commit()
