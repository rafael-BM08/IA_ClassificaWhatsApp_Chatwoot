import uuid

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.api.routes import create_mensagem, list_mensagens
from app.api.security import SessionContext
from app.models import Base, Cliente, Conversa, Usuario
from app.schemas.conversations import MensagemCreate


def test_history_keeps_actual_author_after_reassignment():
    engine = create_engine("sqlite://", execution_options={"schema_translate_map": {"central_av": None}})
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        first = Usuario(nome="Vendedor A", email="a@example.invalid")
        second = Usuario(nome="Vendedor B", email="b@example.invalid")
        client = Cliente(nome="Teste", telefone_e164="+5511900000000")
        db.add_all([first, second, client])
        db.flush()
        conv = Conversa(cliente_id=client.id, vendedor_id=first.id, estado="ATENDIMENTO_HUMANO")
        db.add(conv)
        db.flush()
        for user in (first, second):
            conv.vendedor_id = user.id
            db.flush()
            context = SessionContext(user_id=str(user.id), username="teste", name=user.nome, role="VENDEDOR")
            payload = MensagemCreate(origem_id=f"hml-op-{uuid.uuid4()}", conteudo="Olá", direcao="SAIDA")
            result = create_mensagem(conv.id, payload, context, db)
            assert result.autor_nome == user.nome
            assert create_mensagem(conv.id, payload, context, db).id == result.id
        history = list_mensagens(conv.id, db)
        assert {m.id: m.autor_nome for m in history}[result.id] == second.nome
        assert sorted(m.autor_nome for m in history) == [first.nome, second.nome]
