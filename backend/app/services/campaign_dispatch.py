"""Envio individual e idempotente dos destinatários de uma campanha de homologação."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..api.security import SessionContext
from ..config import Settings
from ..core.enums import CampaignStatus
from ..models import (
    Campanha,
    CampanhaDestinatario,
    CampanhaImagem,
    CampanhaItem,
    Cliente,
    Mensagem,
)
from ..repositories.whatsapp import WhatsAppRepository
from .campaign_lifecycle import campaign_block_reason
from .pendencias_promocionais import campaign_simulation_block_reason
from .whatsapp import (
    ChannelError,
    enabled,
    first_contact,
    send_additional_campaign_image,
)


async def dispatch_campaign(
    session: Session,
    settings: Settings,
    context: SessionContext,
    campaign_id: uuid.UUID,
) -> dict[str, object]:
    if not settings.whatsapp_campaign_send_enabled:
        raise ChannelError("envio de campanhas desabilitado", 403)
    if (
        settings.whatsapp_provider != "WHATSAPP_WEB"
        or not settings.whatsapp_external_send_enabled
        or not settings.whatsapp_current_db_test_send_enabled
    ):
        raise ChannelError("canal de homologação indisponível para campanhas", 503)
    if context.user_id is None:
        raise ChannelError("operador individual obrigatório", 403)
    repo = WhatsAppRepository(session)
    enabled(settings, repo, allow_local_homologation_test=True)
    campaign = session.scalar(
        select(Campanha).where(Campanha.id == campaign_id).with_for_update()
    )
    if campaign is None or (
        context.role == "VENDEDOR"
        and campaign.responsavel_id != uuid.UUID(context.user_id)
    ):
        raise ChannelError("campanha não encontrada", 404)
    if getattr(campaign, "envio_automatico", False):
        raise ChannelError("campanha automática é enviada somente pela fila", 409)
    block_reason = campaign_block_reason(campaign)
    if block_reason:
        raise ChannelError(block_reason, 409)
    if campaign.status not in (CampaignStatus.SIMULADA.value, CampaignStatus.ENVIO_SOLICITADO.value):
        raise ChannelError("simule a campanha antes do envio", 409)
    if not getattr(campaign, "imagem_dados", None) and session.scalar(select(CampanhaItem.id).where(CampanhaItem.campanha_id == campaign_id)) is None:
        raise ChannelError("campanha sem item promocional", 422)
    recipients = list(session.scalars(
        select(CampanhaDestinatario)
        .where(CampanhaDestinatario.campanha_id == campaign_id)
        .order_by(CampanhaDestinatario.created_at, CampanhaDestinatario.id)
    ))
    if not 1 <= len(recipients) <= 4:
        raise ChannelError("selecione de um a quatro destinatários", 422)
    extra_images = list(session.scalars(select(CampanhaImagem).where(
        CampanhaImagem.campanha_id == campaign_id,
    ).order_by(CampanhaImagem.posicao)))

    sources: list[tuple[CampanhaDestinatario, Mensagem]] = []
    for recipient in recipients:
        client = session.get(Cliente, recipient.cliente_id)
        if (
            client is None
            or not client.autorizado_mensagens_teste
            or not recipient.permitido_envio_teste
            or campaign_simulation_block_reason(session, client) is not None
        ):
            raise ChannelError("um destinatário perdeu a autorização de homologação", 403)
        source = session.scalar(select(Mensagem).where(
            Mensagem.origem_id == f"simulacao:{campaign_id}:{client.id}",
            Mensagem.campanha_id == campaign_id,
        ))
        if source is None:
            raise ChannelError("simulação incompleta; nenhum contato foi enviado", 409)
        sources.append((recipient, source))

    sent: list[str] = []
    already_attempted: list[str] = []
    failures: list[dict[str, str]] = []
    for recipient, source in sources:
        session.refresh(campaign)
        block_reason = campaign_block_reason(campaign)
        if block_reason:
            raise ChannelError(block_reason, 409)
        key = f"primeiro:{source.id}"
        previous = repo.delivery(f"reenvio:{source.id}") or repo.delivery(key)
        if previous and previous.estado not in {"ACEITO_API", "ENVIADO", "ENTREGUE", "LIDO"}:
            already_attempted.append(str(recipient.cliente_id))
            continue
        try:
            if previous:
                already_attempted.append(str(recipient.cliente_id))
            else:
                message = await first_contact(session, settings, context, source.id, True, campaign_dispatch=True)
                sent.append(str(message.id))
            for extra in extra_images:
                client = session.get(Cliente, recipient.cliente_id)
                if client is None or not client.autorizado_mensagens_teste or campaign_simulation_block_reason(session, client):
                    raise ChannelError("destinatário perdeu autorização antes da próxima imagem", 403)
                additional = await send_additional_campaign_image(
                    session, settings, context, source, client.telefone_e164,
                    extra.posicao, extra.dados, extra.mime,
                )
                if additional is not None:
                    sent.append(str(additional.id))
        except ChannelError as exc:
            session.rollback()
            failures.append({"cliente_id": str(recipient.cliente_id), "motivo": exc.detail})
            continue
        recipient.enviado_em = datetime.now(UTC)
        session.commit()
    if all(recipient.enviado_em is not None for recipient in recipients):
        campaign.status = CampaignStatus.ENVIO_SOLICITADO.value
        session.commit()
    return {"enviados": sent, "ja_tentados": already_attempted, "falhas": failures}
