from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models import Base, Cliente, ConsentimentoContato
from app.services.bulk_homologation import authorize_valid_clients


def test_authorizes_valid_numbers_only_and_is_idempotent() -> None:
    engine = create_engine("sqlite://", execution_options={"schema_translate_map": {"central_av": None}})
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add_all([
            Cliente(nome="Pendente", telefone_e164="+5511999990001", homologacao=False, autorizado_mensagens_teste=False),
            Cliente(nome="Já autorizado", telefone_e164="+5511999990002", homologacao=True, autorizado_mensagens_teste=True),
            Cliente(nome="Número inválido", telefone_e164="12345", homologacao=False, autorizado_mensagens_teste=True),
        ])
        session.commit()
        first = authorize_valid_clients(session, "TESTE_SEM_ENVIO")
        session.commit()
        second = authorize_valid_clients(session, "TESTE_SEM_ENVIO")
        session.commit()
        clients = {client.nome: client for client in session.scalars(select(Cliente))}
        consents = list(session.scalars(select(ConsentimentoContato)))
    assert first == {"total": 3, "invalidos": 1, "invalidos_desautorizados": 1, "ja_autorizados": 1, "atualizados": 1}
    assert second["atualizados"] == 0
    assert clients["Pendente"].autorizado_mensagens_teste is True
    assert clients["Pendente"].homologacao is True
    assert clients["Número inválido"].autorizado_mensagens_teste is False
    assert len(consents) == 2
    assert {consent.origem for consent in consents} == {"TESTE_SEM_ENVIO", "REVOGACAO_TELEFONE_INVALIDO_LOTE_20261222"}
