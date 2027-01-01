"""Catálogo de clientes da campanha em banco isolado, sem envios externos."""

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.routes import list_campaign_clients
from app.models import Base, Cliente


def test_campaign_list_includes_imported_clients_without_consent() -> None:
    engine = create_engine("sqlite://", execution_options={"schema_translate_map": {"central_av": None}})
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Cliente(nome="Importado", telefone_e164="+5511999990001", autorizado_mensagens_teste=False),
            Cliente(nome="Teste autorizado", telefone_e164="+5511999990002", autorizado_mensagens_teste=True),
        ])
        session.commit()
        clients = list_campaign_clients(session)
    assert [client.nome for client in clients] == ["Importado", "Teste autorizado"]
    assert clients[0].autorizado_mensagens_teste is False
    assert clients[1].autorizado_mensagens_teste is True
