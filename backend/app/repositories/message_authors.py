from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import HistoricoEvento, Mensagem, Usuario

AUTHOR_EVENT = "MENSAGEM_ESCRITA_POR_OPERADOR"


def record_author(session: Session, message: Mensagem, actor_id: UUID) -> None:
    session.add(HistoricoEvento(conversa_id=message.conversa_id, evento=AUTHOR_EVENT,
                                origem="USUARIO", responsavel_id=actor_id, detalhes=str(message.id)))


def author_names(session: Session, conversation_id: UUID) -> dict[str, str]:
    rows = session.execute(
        select(HistoricoEvento.detalhes, Usuario.nome)
        .join(Usuario, Usuario.id == HistoricoEvento.responsavel_id)
        .where(HistoricoEvento.conversa_id == conversation_id, HistoricoEvento.evento == AUTHOR_EVENT)
    )
    return {message_id: name for message_id, name in rows}
