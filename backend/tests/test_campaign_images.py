import base64
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.models import Campanha, CampanhaDestinatario, CampanhaImagem
from app.services.campaign_images import (
    CampaignImageError,
    create_image_campaign,
    decode_campaign_image,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"sample" + b"IEND\xaeB`\x82"


def test_image_validation_rejects_non_images_and_oversize() -> None:
    assert decode_campaign_image(base64.b64encode(PNG).decode()) == (PNG, "image/png")
    with pytest.raises(CampaignImageError, match="válida"):
        decode_campaign_image(base64.b64encode(b"not an image").decode())
    with pytest.raises(CampaignImageError, match="3 MB"):
        decode_campaign_image("A" * (4 * 1024 * 1024 + 9))


def test_image_campaign_requires_authorized_recipient(monkeypatch: pytest.MonkeyPatch) -> None:
    session = MagicMock()
    session.get.return_value = SimpleNamespace(autorizado_mensagens_teste=False)
    monkeypatch.setattr("app.services.campaign_images.campaign_simulation_block_reason", lambda *_: None)
    with pytest.raises(CampaignImageError, match="autorização"):
        create_image_campaign(session, encoded_image=base64.b64encode(PNG).decode(), recipient_ids=[uuid.uuid4()], responsible_id=None)
    session.add.assert_not_called()


def test_image_campaign_creates_snapshot_and_recipient(monkeypatch: pytest.MonkeyPatch) -> None:
    session = MagicMock()
    session.get.return_value = SimpleNamespace(autorizado_mensagens_teste=True)
    monkeypatch.setattr("app.services.campaign_images.campaign_simulation_block_reason", lambda *_: None)
    recipient_id = uuid.uuid4()
    campaign = create_image_campaign(session, encoded_image=base64.b64encode(PNG).decode(), recipient_ids=[recipient_id], responsible_id=uuid.uuid4())
    assert isinstance(campaign, Campanha)
    assert campaign.imagem_dados == PNG
    assert campaign.imagem_mime == "image/png"
    assert campaign.mensagem == "Oferta em imagem"
    assert any(isinstance(call.args[0], CampanhaDestinatario) and call.args[0].cliente_id == recipient_id for call in session.add.call_args_list)
    session.commit.assert_called_once()


def test_manual_campaign_preserves_multiple_photos_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    session = MagicMock()
    session.get.return_value = SimpleNamespace(autorizado_mensagens_teste=True)
    monkeypatch.setattr("app.services.campaign_images.campaign_simulation_block_reason", lambda *_: None)
    encoded = base64.b64encode(PNG).decode()
    create_image_campaign(session, encoded_image=encoded, encoded_images=[encoded, encoded, encoded], recipient_ids=[uuid.uuid4()], responsible_id=uuid.uuid4())
    photos = [call.args[0] for call in session.add.call_args_list if isinstance(call.args[0], CampanhaImagem)]
    assert [photo.posicao for photo in photos] == [1, 2]
    assert all(photo.dados == PNG and photo.mime == "image/png" for photo in photos)
