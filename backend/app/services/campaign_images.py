"""Valida e cria campanhas com uma oferta representada apenas por imagem."""

import base64
import binascii
import uuid
from datetime import date, datetime

from sqlalchemy.orm import Session

from ..models import Campanha, CampanhaDestinatario, CampanhaImagem, Cliente
from .pendencias_promocionais import campaign_simulation_block_reason

MAX_IMAGE_BYTES = 3 * 1024 * 1024


class CampaignImageError(ValueError):
    pass


def decode_campaign_image(encoded: str) -> tuple[bytes, str]:
    if len(encoded) > (MAX_IMAGE_BYTES * 4 // 3 + 8):
        raise CampaignImageError("imagem excede 3 MB")
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise CampaignImageError("imagem inválida") from exc
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise CampaignImageError("imagem excede 3 MB ou está vazia")
    if data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
        return data, "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND\xaeB`\x82" in data[-32:]:
        return data, "image/png"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP" and int.from_bytes(data[4:8], "little") + 8 == len(data):
        return data, "image/webp"
    raise CampaignImageError("use uma imagem JPG, PNG ou WebP válida")


def create_image_campaign(
    session: Session,
    *,
    encoded_image: str,
    recipient_ids: list[uuid.UUID],
    responsible_id: uuid.UUID | None,
    name: str | None = None,
    encoded_images: list[str] | None = None,
    inicio_em: date | None = None,
    fim_em: date | None = None,
) -> Campanha:
    images = encoded_images or [encoded_image]
    if not 1 <= len(images) <= 4:
        raise CampaignImageError("anexe de uma a quatro imagens")
    decoded = [decode_campaign_image(image) for image in images]
    data, mime = decoded[0]
    if not 1 <= len(recipient_ids) <= 4 or len(set(recipient_ids)) != len(recipient_ids):
        raise CampaignImageError("selecione de um a quatro destinatários distintos")
    clients = [session.get(Cliente, recipient_id) for recipient_id in recipient_ids]
    for client in clients:
        if client is None or not client.autorizado_mensagens_teste:
            raise CampaignImageError("destinatário sem autorização de homologação")
        reason = campaign_simulation_block_reason(session, client)
        if reason:
            raise CampaignImageError(reason)
    campaign = Campanha(
        nome=(name or f"Oferta em imagem · {datetime.now().astimezone():%d/%m/%Y %H:%M}").strip(),
        mensagem="Oferta em imagem",
        imagem_mime=mime,
        imagem_dados=data,
        responsavel_id=responsible_id,
        inicio_em=inicio_em,
        fim_em=fim_em,
    )
    session.add(campaign)
    session.flush()
    for position, (extra_data, extra_mime) in enumerate(decoded[1:], start=1):
        session.add(CampanhaImagem(campanha_id=campaign.id, posicao=position, mime=extra_mime, dados=extra_data))
    for recipient_id in recipient_ids:
        session.add(CampanhaDestinatario(
            campanha_id=campaign.id,
            cliente_id=recipient_id,
            permitido_envio_teste=True,
        ))
    session.commit()
    session.refresh(campaign)
    return campaign
