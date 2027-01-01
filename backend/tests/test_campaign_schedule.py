import base64
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.api.routes import list_campanhas
from app.api.security import SessionContext
from app.models import (
    Campanha,
    CampanhaAgendamento,
    CampanhaAgendamentoDestinatario,
    CampanhaDestinatario,
    CampanhaImagem,
    Cliente,
    Usuario,
)
from app.services import campaign_schedule, campaign_schedule_worker
from app.services.campaign_schedule import (
    assign_campaigns,
    create_scheduled_image,
    schedule_status,
    stop_schedule,
)
from app.services.campaign_schedule_worker import (
    automatic_send_enabled,
    claim_due_batch,
    release_unattempted_batch,
    send_scheduled_recipient,
)


def test_assigns_same_image_to_every_client() -> None:
    clients = [SimpleNamespace(id=uuid.uuid4()) for _ in range(8)]
    campaigns = [SimpleNamespace(id=uuid.uuid4())]
    assigned = assign_campaigns(clients, campaigns)
    assert [campaign.id for _, campaign in assigned] == [campaigns[0].id] * 8
    assert len({client.id for client, _ in assigned}) == 8


def test_status_reads_grouped_counts_from_sqlalchemy_result() -> None:
    schedule = SimpleNamespace(id=uuid.uuid4(), status="ATIVO", proximo_lote_em=datetime.now(UTC))
    session = MagicMock()
    session.scalar.return_value = schedule
    # SQLAlchemy's Result exposes keys() and cannot be passed directly to dict().
    session.execute.return_value.all.return_value = [("PENDENTE", 5), ("SOLICITADO", 3)]

    result = schedule_status(session, uuid.uuid4())["agendamento"]

    assert result["total"] == 8
    assert result["solicitados"] == 3
    assert result["status"] == "ATIVO"
    session.execute.return_value.all.assert_called_once_with()


def test_history_shows_full_automatic_queue_not_only_simulated_recipients() -> None:
    now = datetime.now(UTC)
    campaign = SimpleNamespace(
        id=uuid.uuid4(), nome="Oferta", descricao=None, mensagem="Oferta em imagem",
        imagem_mime="image/jpeg", envio_automatico=True, status="SIMULADA",
        ativa=False, created_at=now, updated_at=now, responsavel_id=uuid.uuid4(),
        inicio_em=None, fim_em=None, excluida_em=None,
    )
    session = MagicMock()
    session.execute.return_value.all.return_value = [
        (campaign, 0, 9, 9, 799, 9, "ATIVO"),
    ]
    context = SessionContext(user_id=str(campaign.responsavel_id), username="seller", name="Seller", role="VENDEDOR")

    result = list_campanhas(context, session)[0]

    assert result["status"] == "AGENDADA"
    assert result["destinatarios_count"] == 799
    assert result["destinatarios_processados"] == 9


def test_automatic_queue_waits_until_real_send_is_enabled() -> None:
    settings = SimpleNamespace(
        whatsapp_campaign_send_enabled=True,
        whatsapp_provider="WHATSAPP_WEB",
        whatsapp_enabled=True,
        whatsapp_web_enabled=True,
        whatsapp_external_send_enabled=True,
        whatsapp_live_authorized=True,
        whatsapp_external_backup_verified=True,
        whatsapp_current_db_test_send_enabled=True,
    )
    assert automatic_send_enabled(settings)
    settings.whatsapp_campaign_send_enabled = False
    assert not automatic_send_enabled(settings)


def test_repeated_creation_key_returns_existing_campaign_without_new_schedule() -> None:
    owner_id = uuid.uuid4()
    image = b"\x89PNG\r\n\x1a\n" + b"sample" + b"IEND\xaeB`\x82"
    existing = SimpleNamespace(id=uuid.uuid4(), responsavel_id=owner_id, imagem_dados=image, imagem_mime="image/png", inicio_em=None, fim_em=None)
    schedule = SimpleNamespace(id=uuid.uuid4())
    session = MagicMock()
    session.scalar.side_effect = [existing, schedule, 7]
    session.scalars.return_value = []
    campaign, found_schedule, total = create_scheduled_image(session, owner_id, base64.b64encode(image).decode(), uuid.uuid4())
    assert (campaign, found_schedule, total) == (existing, schedule, 7)
    session.add.assert_not_called()
    session.commit.assert_called_once()


def test_automatic_campaign_saves_extra_photos_in_attachment_order(monkeypatch: pytest.MonkeyPatch) -> None:
    image = b"\x89PNG\r\n\x1a\n" + b"sample" + b"IEND\xaeB`\x82"
    encoded = base64.b64encode(image).decode()
    session = MagicMock()
    session.scalar.side_effect = [None, None]
    session.get.return_value = SimpleNamespace(ativo=True, excluido_em=None, tipo_usuario="VENDEDOR")
    monkeypatch.setattr(campaign_schedule, "_eligible_clients", lambda _session: [])
    campaign, _, total = create_scheduled_image(
        session, uuid.uuid4(), encoded, uuid.uuid4(), encoded_images=[encoded, encoded, encoded],
    )
    photos = [call.args[0] for call in session.add.call_args_list if isinstance(call.args[0], CampanhaImagem)]
    assert total == 0
    assert campaign.imagem_dados == image
    assert [photo.posicao for photo in photos] == [1, 2]
    assert [photo.dados for photo in photos] == [image, image]


def test_automatic_creation_key_rejects_changed_photo_sequence() -> None:
    image = b"\x89PNG\r\n\x1a\n" + b"sample" + b"IEND\xaeB`\x82"
    encoded = base64.b64encode(image).decode()
    owner_id = uuid.uuid4()
    existing = SimpleNamespace(id=uuid.uuid4(), responsavel_id=owner_id, imagem_dados=image, imagem_mime="image/png", inicio_em=None, fim_em=None)
    session = MagicMock()
    session.scalar.return_value = existing
    session.scalars.return_value = [SimpleNamespace(dados=image, mime="image/png")]
    with pytest.raises(campaign_schedule.CampaignImageError, match="identificador"):
        create_scheduled_image(session, owner_id, encoded, uuid.uuid4(), encoded_images=[encoded])
    session.add.assert_not_called()


def test_automatic_campaign_sends_every_photo_in_order(monkeypatch: pytest.MonkeyPatch) -> None:
    row_id = uuid.uuid4()
    schedule = SimpleNamespace(id=uuid.uuid4(), status="ATIVO", responsavel_id=uuid.uuid4())
    campaign = SimpleNamespace(id=uuid.uuid4(), imagem_dados=b"first", mensagem="Oferta", status="AGENDADA")
    client = SimpleNamespace(id=uuid.uuid4(), autorizado_mensagens_teste=True, telefone_e164="+5511999999999")
    owner = SimpleNamespace(id=schedule.responsavel_id, ativo=True, excluido_em=None, nome_usuario="seller", nome="Seller")
    row = SimpleNamespace(id=row_id, status="PROCESSANDO", agendamento_id=schedule.id, campanha_id=campaign.id, cliente_id=client.id)
    conversation = SimpleNamespace(id=uuid.uuid4())
    source = SimpleNamespace(id=uuid.uuid4())
    recipient = SimpleNamespace(id=uuid.uuid4(), enviado_em=None)
    extras = [SimpleNamespace(posicao=1, dados=b"second", mime="image/png"), SimpleNamespace(posicao=2, dados=b"third", mime="image/jpeg")]
    session = MagicMock()
    session.scalar.side_effect = [row, conversation, source, recipient]
    session.scalars.return_value = extras
    entities = {CampanhaAgendamento: schedule, Campanha: campaign, Cliente: client, Usuario: owner, CampanhaAgendamentoDestinatario: row, CampanhaDestinatario: recipient}
    session.get.side_effect = lambda model, _id: entities[model]
    monkeypatch.setattr(campaign_schedule_worker, "WhatsAppRepository", lambda _session: MagicMock())
    monkeypatch.setattr(campaign_schedule_worker, "campaign_simulation_block_reason", lambda *_args: None)
    monkeypatch.setattr(campaign_schedule_worker, "audit", lambda *_args: None)
    order: list[object] = []
    async def send_first(*_args: object, **_kwargs: object) -> None:
        order.append("first")
    async def send_extra(*args: object) -> None:
        order.append((args[5], args[6]))
    monkeypatch.setattr(campaign_schedule_worker, "first_contact", send_first)
    monkeypatch.setattr(campaign_schedule_worker, "send_additional_campaign_image", send_extra)

    operation = send_scheduled_recipient(session, MagicMock(), row_id)
    with pytest.raises(StopIteration):
        operation.send(None)

    assert order == ["first", (1, b"second"), (2, b"third")]
    assert row.status == "SOLICITADO"
    assert recipient.enviado_em is not None


def test_claims_only_three_and_waits_two_minutes_for_next_batch() -> None:
    now = datetime.now(UTC)
    schedule = SimpleNamespace(id=uuid.uuid4(), campanha_1_id=uuid.uuid4(), proximo_lote_em=now)
    rows = [SimpleNamespace(id=uuid.uuid4(), status="PENDENTE") for _ in range(3)]
    session = MagicMock()
    session.scalars.side_effect = [[], rows]
    session.scalar.side_effect = [schedule, None]
    session.get.return_value = SimpleNamespace(inicio_em=None, fim_em=None, excluida_em=None)
    claimed = claim_due_batch(session, now)
    assert claimed == [row.id for row in rows]
    assert all(row.status == "PROCESSANDO" for row in rows)
    assert schedule.proximo_lote_em == now + timedelta(minutes=2)
    session.commit.assert_called_once()


def test_expired_campaign_cancels_pending_without_claiming_provider_work() -> None:
    now = datetime(2026, 12, 24, 12, tzinfo=UTC)
    schedule = SimpleNamespace(id=uuid.uuid4(), campanha_1_id=uuid.uuid4(), status="ATIVO", proximo_lote_em=now)
    pending = [SimpleNamespace(status="PENDENTE", motivo=None) for _ in range(3)]
    session = MagicMock()
    session.scalars.side_effect = [[], pending]
    session.scalar.return_value = schedule
    session.get.return_value = SimpleNamespace(fim_em=datetime(2026, 12, 23, tzinfo=UTC).date(), inicio_em=None, excluida_em=None)
    assert claim_due_batch(session, now) == []
    assert schedule.status == "CONCLUIDO"
    assert all(row.status == "CANCELADO" and row.motivo == "Campanha expirada" for row in pending)


def test_interrupted_attempt_is_marked_uncertain_without_requeue() -> None:
    now = datetime.now(UTC)
    stale = SimpleNamespace(status="PROCESSANDO", updated_at=now - timedelta(minutes=6), motivo=None)
    session = MagicMock()
    session.scalars.return_value = [stale]
    session.scalar.return_value = None
    assert claim_due_batch(session, now) == []
    assert stale.status == "INCERTO"
    assert "histórico" in stale.motivo


def test_disconnection_releases_only_unattempted_recipients() -> None:
    now = datetime.now(UTC)
    schedule = SimpleNamespace(status="ATIVO", proximo_lote_em=None)
    pending = [SimpleNamespace(id=uuid.uuid4(), status="PROCESSANDO", agendamento_id=uuid.uuid4()) for _ in range(2)]
    session = MagicMock()
    session.scalars.return_value = pending
    session.get.return_value = schedule
    release_unattempted_batch(session, [row.id for row in pending], now)
    assert all(row.status == "PENDENTE" for row in pending)
    assert schedule.proximo_lote_em == now + timedelta(minutes=2)


def test_stop_cancels_pending_recipients() -> None:
    schedule = SimpleNamespace(id=uuid.uuid4(), status="ATIVO", proximo_lote_em=datetime.now(UTC), campanha_1_id=uuid.uuid4(), campanha_2_id=uuid.uuid4(), campanha_3_id=uuid.uuid4())
    rows = [SimpleNamespace(status="PENDENTE") for _ in range(2)]
    session = MagicMock()
    session.scalar.return_value = schedule
    session.scalars.return_value = rows
    assert stop_schedule(session, uuid.uuid4())
    assert schedule.status == "PARADO"
    assert schedule.proximo_lote_em is None
    assert all(row.status == "CANCELADO" for row in rows)
    session.commit.assert_called_once()


def test_revoked_authorization_never_contacts_provider() -> None:
    row = SimpleNamespace(id=uuid.uuid4(), status="PROCESSANDO", agendamento_id=uuid.uuid4(), campanha_id=uuid.uuid4(), cliente_id=uuid.uuid4(), motivo=None)
    schedule = SimpleNamespace(status="ATIVO", responsavel_id=uuid.uuid4())
    campaign = SimpleNamespace(imagem_dados=b"image")
    client = SimpleNamespace(autorizado_mensagens_teste=False)
    owner = SimpleNamespace(ativo=True, excluido_em=None)
    session = MagicMock()
    session.scalar.return_value = row
    session.get.side_effect = [schedule, campaign, client, owner]
    operation = send_scheduled_recipient(session, MagicMock(), row.id)
    with pytest.raises(StopIteration):
        operation.send(None)
    assert row.status == "IGNORADO"
    assert row.motivo == "Autorização ausente"
    session.commit.assert_called_once()
