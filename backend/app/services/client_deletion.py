"""Remove um cliente e seus registros operacionais em uma unica transacao."""

import uuid

from sqlalchemy import delete, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..models import (
    Atendimento,
    CampanhaAgendamentoDestinatario,
    CampanhaDestinatario,
    ClassificacaoIA,
    ClassificacaoRevisao,
    Cliente,
    ConsentimentoContato,
    Conversa,
    HistoricoEvento,
    Mensagem,
    PendenciaPromocional,
    WhatsAppAutorizacao,
    WhatsAppEnvio,
    WhatsAppEvento,
)


class ClientDeletionConflict(Exception):
    """Um vinculo novo ou nao mapeado impediu a exclusao atomica."""


def delete_client(session: Session, client_id: uuid.UUID) -> bool:
    """Apaga somente dados do cliente; campanhas e auditoria global permanecem."""
    try:
        client = session.scalar(
            select(Cliente).where(Cliente.id == client_id).with_for_update()
        )
        if client is None:
            return False

        conversations = select(Conversa.id).where(Conversa.cliente_id == client_id)
        messages = select(Mensagem.id).where(Mensagem.conversa_id.in_(conversations))
        external_ids = select(WhatsAppEnvio.externo_id).where(
            WhatsAppEnvio.mensagem_id.in_(messages),
            WhatsAppEnvio.externo_id.is_not(None),
        )

        # Alguns eventos de status possuem apenas o identificador externo.
        session.execute(delete(WhatsAppEvento).where(or_(
            WhatsAppEvento.mensagem_id.in_(messages),
            WhatsAppEvento.externo_id.in_(external_ids),
        )))
        session.execute(delete(WhatsAppEnvio).where(WhatsAppEnvio.mensagem_id.in_(messages)))
        session.execute(delete(WhatsAppAutorizacao).where(WhatsAppAutorizacao.conversa_id.in_(conversations)))
        session.execute(delete(ClassificacaoRevisao).where(ClassificacaoRevisao.conversa_id.in_(conversations)))
        session.execute(delete(PendenciaPromocional).where(PendenciaPromocional.cliente_id == client_id))
        session.execute(delete(ClassificacaoIA).where(ClassificacaoIA.conversa_id.in_(conversations)))
        session.execute(delete(HistoricoEvento).where(HistoricoEvento.conversa_id.in_(conversations)))
        session.execute(delete(Atendimento).where(Atendimento.conversa_id.in_(conversations)))
        session.execute(delete(Mensagem).where(Mensagem.conversa_id.in_(conversations)))
        session.execute(delete(Conversa).where(Conversa.cliente_id == client_id))
        session.execute(delete(CampanhaDestinatario).where(CampanhaDestinatario.cliente_id == client_id))
        session.execute(delete(CampanhaAgendamentoDestinatario).where(CampanhaAgendamentoDestinatario.cliente_id == client_id))
        session.execute(delete(ConsentimentoContato).where(ConsentimentoContato.cliente_id == client_id))
        session.delete(client)
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ClientDeletionConflict("registros vinculados impediram a exclusao integral") from exc
    return True
