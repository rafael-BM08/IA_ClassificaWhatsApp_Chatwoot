"""Teste destrutivo exclusivo do banco descartável identificado explicitamente."""

import hashlib
import hmac
import json
import os
import subprocess
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ProgrammingError
from sqlalchemy.orm import Session

from app.api import whatsapp as whatsapp_api
from app.config import Settings
from app.db.session import get_session
from app.main import app
from app.models import Cliente, Conversa, Mensagem, Usuario, WhatsAppEnvio
from app.repositories.whatsapp import WhatsAppRepository
from app.services import maintenance
from app.services.users import hash_password
from app.services.whatsapp import ChannelError, reconcile_audit_receipt


@pytest.mark.skipif(not os.getenv("CCAV_DISPOSABLE_URL"), reason="banco descartável não configurado")
def test_disposable_cleanup_preserves_audit_and_rolls_back(monkeypatch):
    url = make_url(os.environ["CCAV_DISPOSABLE_URL"])
    assert (url.host, url.port, url.database) == ("127.0.0.1", 55432, "central_av_limpeza_descartavel_1045a1")
    engine = create_engine(url)
    run = uuid.uuid4().hex
    with Session(engine) as db:
        assert db.execute(text("select current_database(),inet_server_port()")).one() == (url.database, 55432)
        prior_audits = db.execute(text("select count(*) from central_av.whatsapp_auditoria_envios")).scalar_one()
        admin = Usuario(nome="Administrador ficticio", email=f"{run}@example.invalid", nome_usuario=f"teste_{run}", senha_hash=hash_password("Ficticia8!"), tipo_usuario="ADMINISTRADOR")
        client = Cliente(nome="Cliente ficticio", telefone_e164="+5511900000001")
        db.add_all([admin, client]); db.flush()
        conv = Conversa(cliente_id=client.id, estado="FINALIZADO"); db.add(conv); db.flush()
        message = Mensagem(conversa_id=conv.id, origem_id=f"fixture:{run}", direcao="SAIDA", conteudo="mensagem ficticia")
        db.add(message); db.flush()
        delivery = WhatsAppEnvio(chave=run, mensagem_id=message.id, provedor="META", estado="INCERTO", externo_id="teste-" + run)
        db.add(delivery); db.flush()
        db.execute(text("""insert into central_av.whatsapp_auditoria_envios
            (envio_id,chave,origem_id,provedor,externo_id,estado,solicitado_em,atualizado_em)
            values (:id,:chave,:origem,'META',:external,'INCERTO',now(),now())"""),
            {"id": delivery.id, "chave": run, "origem": message.origem_id, "external": delivery.externo_id})
        admin_id = str(admin.id); db.commit()

    dump = Path(tempfile.mkdtemp(prefix="limpeza_descartavel_", dir=r"C:\Backups\Central_Comercial_AV\e1042_atual_20261123_163342")) / "backup_descartavel.dump"
    env = dict(os.environ, PGPASSWORD=url.password or "")
    subprocess.run([str(Path(r"C:\Program Files\PostgreSQL\17\bin\pg_dump.exe")), "-h", url.host, "-p", str(url.port), "-U", url.username, "-w", "-Fc", "-f", str(dump), url.database], env=env, check=True, capture_output=True)
    subprocess.run([str(Path(r"C:\Program Files\PostgreSQL\17\bin\pg_restore.exe")), "-l", str(dump)], check=True, capture_output=True)
    assert dump.stat().st_size > 0

    with Session(engine) as db:
        with pytest.raises(HTTPException) as denied:
            maintenance.execute_disposable(db, administrator_id=admin_id, password="errada", confirmation=maintenance.CONFIRMATION)
        assert denied.value.status_code == 403
        original_order = maintenance._fk_order
        monkeypatch.setattr(maintenance, "_fk_order", lambda session, tables: original_order(session, tables) + ["inexistente"])
        with pytest.raises(ProgrammingError):
            maintenance.execute_disposable(db, administrator_id=admin_id, password="Ficticia8!", confirmation=maintenance.CONFIRMATION)
        assert db.execute(text("select count(*) from central_av.mensagens")).scalar_one() == 1
        db.rollback()
        monkeypatch.setattr(maintenance, "_fk_order", original_order)
        result = maintenance.execute_disposable(db, administrator_id=admin_id, password="Ficticia8!", confirmation=maintenance.CONFIRMATION)
        assert result["audit_preserved"] == prior_audits + 1
        assert not any(result["remaining"].values())
    with Session(engine) as db:
        assert db.execute(text("select estado from central_av.whatsapp_auditoria_envios where chave=:chave"), {"chave": run}).scalar_one() == "INCERTO"
        assert reconcile_audit_receipt(db, "META", "teste-" + run, "ENTREGUE", datetime.now(UTC))
        assert db.execute(text("select estado from central_av.whatsapp_auditoria_envios where chave=:chave"), {"chave": run}).scalar_one() == "ENTREGUE"
        duplicate = db.execute(text("""insert into central_av.whatsapp_auditoria_envios
            (envio_id,chave,origem_id,provedor,estado,solicitado_em,atualizado_em)
            values (:id,:chave,:origem,'META','SOLICITADO',now(),now())
            on conflict do nothing returning envio_id"""), {"id": uuid.uuid4(), "chave": run, "origem": f"fixture:{run}"}).scalar_one_or_none()
        assert duplicate is None
        fresh = db.execute(text("""insert into central_av.whatsapp_auditoria_envios
            (envio_id,chave,origem_id,provedor,estado,solicitado_em,atualizado_em)
            values (:id,:chave,:origem,'META','SOLICITADO',now(),now())
            on conflict do nothing returning envio_id"""), {"id": uuid.uuid4(), "chave": uuid.uuid4().hex, "origem": f"nova:{run}"}).scalar_one_or_none()
        assert fresh is not None
        db.rollback()
    engine.dispose()


@pytest.mark.skipif(not os.getenv("CCAV_DISPOSABLE_URL"), reason="banco descartável não configurado")
@pytest.mark.parametrize("provider", ["META", "WHATSAPP_WEB"])
def test_late_receipt_without_message(provider):
    url = make_url(os.environ["CCAV_DISPOSABLE_URL"])
    assert (url.host, url.port, url.database) == ("127.0.0.1", 55432, "central_av_limpeza_descartavel_1045a1")
    engine = create_engine(url)
    run = uuid.uuid4().hex
    external = "teste-" + run
    with Session(engine) as db:
        db.execute(text("""insert into central_av.whatsapp_auditoria_envios
            (envio_id,chave,origem_id,provedor,externo_id,estado,solicitado_em,atualizado_em)
            values (:id,:chave,:origem,:provider,:external,'ACEITO_API',now(),now())"""),
            {"id": uuid.uuid4(), "chave": run, "origem": "teste:" + run, "provider": provider, "external": external})
        now = datetime.now(UTC)
        assert reconcile_audit_receipt(db, provider, external, "ENTREGUE", now)
        assert not reconcile_audit_receipt(db, provider, external, "ENTREGUE", now)
        assert reconcile_audit_receipt(db, provider, external, "ENVIADO", now)
        assert db.execute(text("select estado from central_av.whatsapp_auditoria_envios where externo_id=:external"), {"external": external}).scalar_one() == "ENTREGUE"
        wrong = "META" if provider == "WHATSAPP_WEB" else "WHATSAPP_WEB"
        assert reconcile_audit_receipt(db, wrong, external, "LIDO", now)
        assert db.execute(text("select estado from central_av.whatsapp_auditoria_envios where externo_id=:external"), {"external": external}).scalar_one() == "ENTREGUE"
        with pytest.raises(ChannelError):
            reconcile_audit_receipt(db, provider, external, "INVALIDO", now)
        db.rollback()
    engine.dispose()


@pytest.mark.skipif(not os.getenv("CCAV_DISPOSABLE_URL"), reason="banco descartável não configurado")
def test_signed_web_receipt_after_message_removal(monkeypatch):
    url = make_url(os.environ["CCAV_DISPOSABLE_URL"])
    assert (url.host, url.port, url.database) == ("127.0.0.1", 55432, "central_av_limpeza_descartavel_1045a1")
    engine = create_engine(url)
    run = uuid.uuid4().hex
    external = "fixture-" + run
    with Session(engine) as db:
        db.execute(text("""insert into central_av.whatsapp_auditoria_envios
            (envio_id,chave,origem_id,provedor,externo_id,estado,solicitado_em,atualizado_em)
            values (:id,:chave,:origem,'WHATSAPP_WEB',:external,'ACEITO_API',now(),now())"""),
            {"id": uuid.uuid4(), "chave": run, "origem": "web-fixture:" + run, "external": external})
        db.commit()
    settings = Settings(whatsapp_provider="WHATSAPP_WEB", whatsapp_web_enabled=True, whatsapp_web_event_secret="segredo-ficticio")
    monkeypatch.setattr(whatsapp_api, "get_settings", lambda: settings)
    monkeypatch.setattr(WhatsAppRepository, "assert_isolated_role", lambda self: None)

    def isolated_session():
        with Session(engine, expire_on_commit=False, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_session] = isolated_session
    try:
        body = json.dumps({"kind": "receipt", "external_id": external, "status": "delivered", "timestamp": str(int(datetime.now(UTC).timestamp()))}).encode()
        signature = "sha256=" + hmac.new(b"segredo-ficticio", body, hashlib.sha256).hexdigest()
        with TestClient(app) as client:
            assert client.post("/webhooks/whatsapp/events", content=body, headers={"X-Central-WhatsApp-Web-Signature": "invalida"}).status_code == 403
            for _ in range(2):
                assert client.post("/webhooks/whatsapp/events", content=body, headers={"X-Central-WhatsApp-Web-Signature": signature}).status_code == 200
        with Session(engine) as db:
            assert db.execute(text("select estado from central_av.whatsapp_auditoria_envios where externo_id=:external"), {"external": external}).scalar_one() == "ENTREGUE"
            assert db.execute(text("select count(*) from central_av.whatsapp_recibos_auditoria where externo_id=:external"), {"external": external}).scalar_one() == 1
    finally:
        app.dependency_overrides.pop(get_session, None)
        engine.dispose()


@pytest.mark.skipif(not os.getenv("CCAV_DISPOSABLE_URL"), reason="banco descartável não configurado")
def test_signed_meta_receipt_after_message_removal(monkeypatch):
    url = make_url(os.environ["CCAV_DISPOSABLE_URL"])
    assert (url.host, url.port, url.database) == ("127.0.0.1", 55432, "central_av_limpeza_descartavel_1045a1")
    engine = create_engine(url)
    run = uuid.uuid4().hex
    external = "meta-fixture-" + run
    with Session(engine) as db:
        db.execute(text("""insert into central_av.whatsapp_auditoria_envios
            (envio_id,chave,origem_id,provedor,externo_id,estado,solicitado_em,atualizado_em)
            values (:id,:chave,:origem,'META',:external,'ACEITO_API',now(),now())"""),
            {"id": uuid.uuid4(), "chave": run, "origem": "meta-fixture:" + run, "external": external})
        db.commit()
    settings = Settings(whatsapp_provider="META", whatsapp_enabled=True, homologation_enabled=True,
                        whatsapp_live_authorized=True, whatsapp_external_backup_verified=True,
                        whatsapp_waba_id="conta-ficticia", whatsapp_phone_number_id="numero-ficticio",
                        whatsapp_app_secret="segredo-ficticio")
    monkeypatch.setattr(whatsapp_api, "get_settings", lambda: settings)
    monkeypatch.setattr(WhatsAppRepository, "assert_isolated_role", lambda self: None)

    def isolated_session():
        with Session(engine, expire_on_commit=False, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_session] = isolated_session
    try:
        now = str(int(datetime.now(UTC).timestamp()))
        payload = {"object": "whatsapp_business_account", "entry": [{"id": "conta-ficticia", "changes": [{"field": "messages", "value": {"metadata": {"phone_number_id": "numero-ficticio"}, "statuses": [{"id": external, "status": "delivered", "timestamp": now}]}}]}]}
        body = json.dumps(payload).encode()
        signature = "sha256=" + hmac.new(b"segredo-ficticio", body, hashlib.sha256).hexdigest()
        with TestClient(app, base_url="https://testserver") as client:
            assert client.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": "invalida"}).status_code == 403
            for _ in range(2):
                assert client.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": signature}).status_code == 200
        with Session(engine) as db:
            assert db.execute(text("select estado from central_av.whatsapp_auditoria_envios where externo_id=:external"), {"external": external}).scalar_one() == "ENTREGUE"
            assert db.execute(text("select count(*) from central_av.whatsapp_recibos_auditoria where externo_id=:external"), {"external": external}).scalar_one() == 1
    finally:
        app.dependency_overrides.pop(get_session, None)
        engine.dispose()
