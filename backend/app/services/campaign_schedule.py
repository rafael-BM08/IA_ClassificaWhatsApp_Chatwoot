"""Criação e distribuição persistente de uma campanha de imagem."""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from ..core.enums import CampaignStatus
from ..models import (
    Campanha,
    CampanhaAgendamento,
    CampanhaAgendamentoDestinatario,
    CampanhaImagem,
    Cliente,
    Usuario,
)
from .campaign_images import CampaignImageError, decode_campaign_image
from .pendencias_promocionais import campaign_simulation_block_reasons


def _eligible_clients(session: Session) -> list[Cliente]:
    clients = list(session.scalars(select(Cliente).where(
        Cliente.ativo.is_(True),
        Cliente.homologacao.is_(True),
        Cliente.autorizado_mensagens_teste.is_(True),
        Cliente.bloqueado.is_(False),
        Cliente.retencao_promocional.is_(False),
    ).order_by(Cliente.created_at, Cliente.id)))
    reasons = campaign_simulation_block_reasons(session, clients)
    return [client for client in clients if reasons[client.id] is None]


def assign_campaigns(clients: list[Cliente], campaigns: list[Campanha]) -> list[tuple[Cliente, Campanha]]:
    if len(campaigns) != 1:
        raise ValueError("uma campanha é obrigatória")
    return [(client, campaigns[0]) for client in clients]


def create_scheduled_image(
    session: Session, owner_id: uuid.UUID, encoded_image: str, origin_id: uuid.UUID,
    encoded_images: list[str] | None = None,
    inicio_em: date | None = None, fim_em: date | None = None,
) -> tuple[Campanha, CampanhaAgendamento | None, int]:
    images = encoded_images if encoded_images is not None else [encoded_image]
    if not 1 <= len(images) <= 4:
        raise CampaignImageError("anexe de uma a quatro imagens")
    decoded = [decode_campaign_image(image) for image in images]
    data, mime = decoded[0]
    # Serializa a criação e impede duas filas globais concorrentes.
    session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": 8_916_231_407})
    existing = session.scalar(select(Campanha).where(Campanha.criacao_origem_id == str(origin_id)))
    if existing is not None:
        stored_extras = list(session.scalars(select(CampanhaImagem).where(
            CampanhaImagem.campanha_id == existing.id,
        ).order_by(CampanhaImagem.posicao)))
        if (existing.responsavel_id != owner_id or existing.imagem_dados != data
                or existing.imagem_mime != mime
                or existing.inicio_em != inicio_em or existing.fim_em != fim_em
                or [(photo.dados, photo.mime) for photo in stored_extras] != decoded[1:]):
            raise CampaignImageError("identificador de criação já usado para outra imagem")
        schedule = session.scalar(select(CampanhaAgendamento).where(or_(
            CampanhaAgendamento.campanha_1_id == existing.id,
            CampanhaAgendamento.campanha_2_id == existing.id,
            CampanhaAgendamento.campanha_3_id == existing.id,
        )).limit(1))
        total = int(session.scalar(select(func.count(CampanhaAgendamentoDestinatario.id)).where(
            CampanhaAgendamentoDestinatario.agendamento_id == schedule.id,
        )) or 0) if schedule is not None else 0
        session.commit()
        return existing, schedule, total
    owner = session.get(Usuario, owner_id)
    if owner is None or not owner.ativo or owner.excluido_em is not None or owner.tipo_usuario != "VENDEDOR":
        raise CampaignImageError("vendedor ativo obrigatório")
    active = session.scalar(select(CampanhaAgendamento.id).where(
        CampanhaAgendamento.status == "ATIVO",
    ))
    if active is not None:
        raise CampaignImageError("aguarde o agendamento atual terminar antes de criar outra campanha automática")
    campaign = Campanha(
        nome=f"Oferta em imagem · {datetime.now(UTC):%d/%m/%Y %H:%M}",
        mensagem="Oferta em imagem",
        imagem_mime=mime,
        imagem_dados=data,
        envio_automatico=True,
        inicio_em=inicio_em,
        fim_em=fim_em,
        criacao_origem_id=str(origin_id),
        responsavel_id=owner_id,
    )
    session.add(campaign)
    session.flush()
    for position, (extra_data, extra_mime) in enumerate(decoded[1:], start=1):
        session.add(CampanhaImagem(
            campanha_id=campaign.id, posicao=position, mime=extra_mime, dados=extra_data,
        ))
    clients = _eligible_clients(session)
    schedule = CampanhaAgendamento(
        responsavel_id=owner_id,
        campanha_1_id=campaign.id,
        campanha_2_id=campaign.id,
        campanha_3_id=campaign.id,
        status="ATIVO" if clients else "CONCLUIDO",
        proximo_lote_em=datetime.now(UTC) if clients else None,
    )
    session.add(schedule)
    session.flush()
    for position, (client, assigned_campaign) in enumerate(assign_campaigns(clients, [campaign])):
        session.add(CampanhaAgendamentoDestinatario(
            agendamento_id=schedule.id,
            cliente_id=client.id,
            campanha_id=assigned_campaign.id,
            posicao=position,
            status="PENDENTE",
        ))
    campaign.status = CampaignStatus.AGENDADA.value if clients else CampaignStatus.ENCERRADA.value
    session.commit()
    session.refresh(campaign)
    return campaign, schedule, len(clients)


def schedule_status(session: Session, owner_id: uuid.UUID) -> dict[str, object]:
    schedule = session.scalar(select(CampanhaAgendamento).where(
        CampanhaAgendamento.responsavel_id == owner_id,
    ).order_by(CampanhaAgendamento.created_at.desc(), CampanhaAgendamento.id.desc()).limit(1))
    if schedule is None:
        return {"preparadas": 0, "agendamento": None}
    counts = dict(session.execute(select(CampanhaAgendamentoDestinatario.status, func.count()).where(
        CampanhaAgendamentoDestinatario.agendamento_id == schedule.id,
    ).group_by(CampanhaAgendamentoDestinatario.status)).all())
    return {"preparadas": 0, "agendamento": {
        "id": str(schedule.id),
        "status": schedule.status,
        "total": sum(counts.values()),
        "solicitados": counts.get("SOLICITADO", 0),
        "ignorados": counts.get("IGNORADO", 0),
        "falhas": counts.get("FALHA", 0),
        "incertos": counts.get("INCERTO", 0),
        "proximo_lote_em": schedule.proximo_lote_em.isoformat() if schedule.proximo_lote_em else None,
    }}


def stop_schedule(session: Session, owner_id: uuid.UUID) -> bool:
    schedule = session.scalar(select(CampanhaAgendamento).where(
        CampanhaAgendamento.responsavel_id == owner_id,
        CampanhaAgendamento.status == "ATIVO",
    ).with_for_update().limit(1))
    if schedule is None:
        return False
    schedule.status = "PARADO"
    schedule.proximo_lote_em = None
    for campaign_id in {schedule.campanha_1_id, schedule.campanha_2_id, schedule.campanha_3_id}:
        campaign = session.get(Campanha, campaign_id)
        if campaign is not None:
            campaign.status = CampaignStatus.ENCERRADA.value
    for row in session.scalars(select(CampanhaAgendamentoDestinatario).where(
        CampanhaAgendamentoDestinatario.agendamento_id == schedule.id,
        CampanhaAgendamentoDestinatario.status == "PENDENTE",
    )):
        row.status = "CANCELADO"
    session.commit()
    return True
