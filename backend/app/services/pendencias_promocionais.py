"""Pendências que suspendem promoção independentemente da classificação de IA."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from ..core.enums import ConversationState
from ..models import (
    ClassificacaoIA,
    Cliente,
    Conversa,
    HistoricoEvento,
    Mensagem,
    PendenciaPromocional,
)
from ..schemas.conversations import is_valid_brazilian_e164


class PendingResolutionError(ValueError):
    pass


def resolve_pending(session: Session, pending_id: uuid.UUID, decision: str, justification: str, reviewer_id: uuid.UUID, expected_updated_at: datetime) -> PendenciaPromocional:
    conversation_id = session.scalar(select(PendenciaPromocional.conversa_id).where(PendenciaPromocional.id == pending_id))
    if conversation_id is None:
        raise LookupError("pendência não encontrada")
    # Mesma ordem de locks da revisão: conversa antes da pendência.
    session.scalar(select(Conversa).where(Conversa.id == conversation_id).with_for_update())
    pending = session.scalar(select(PendenciaPromocional).where(PendenciaPromocional.id == pending_id).with_for_update())
    if pending.status != "PENDENTE" or pending.updated_at != expected_updated_at:
        raise PendingResolutionError("pendência alterada; recarregue antes de decidir")
    client = session.scalar(select(Cliente).where(Cliente.id == pending.cliente_id).with_for_update())
    if decision == "CONFIRMAR_NAO_CONTATO":
        client.bloqueado = True
        pending.status = "BLOQUEADA"
    elif decision == "RESOLVER":
        pending.status = "RESOLVIDA"
        retained = session.get(ClassificacaoIA, client.retencao_classificacao_id) if client.retencao_classificacao_id else None
        if retained is not None and retained.mensagem_id == pending.mensagem_id:
            client.retencao_promocional = False
            client.retencao_classificacao_id = None
    elif decision != "MANTER_PENDENTE":
        raise PendingResolutionError("decisão inválida")
    pending.updated_at = datetime.now(UTC)
    pending.responsavel_id = reviewer_id
    pending.justificativa = justification
    if pending.status != "PENDENTE":
        pending.resolvida_em = pending.updated_at
    # Preserva bloqueio definitivo e retenções de outras mensagens.
    session.add(HistoricoEvento(conversa_id=pending.conversa_id, evento="PENDENCIA_PROMOCIONAL_DECISAO_ADMINISTRATIVA", origem="USUARIO", responsavel_id=reviewer_id, detalhes=f"pendencia={pending.id}; decisao={decision}; justificativa={justification}"))
    return pending


def has_open_pending(session: Session, client_id: uuid.UUID) -> bool:
    statement = select(exists().where(PendenciaPromocional.cliente_id == client_id, PendenciaPromocional.status == "PENDENTE"))
    return bool(session.scalar(statement))


def campaign_simulation_block_reason(
    session: Session, client: Cliente, *, pending_open: bool | None = None
) -> str | None:
    """Return the specific reason a client cannot receive a simulated campaign."""
    if not client.ativo:
        return "Cliente inativo. Ative o cadastro antes de incluí-lo."
    if not client.homologacao:
        return "Cliente fora do ambiente de homologação."
    if client.bloqueado:
        return "Cliente bloqueado para novos contatos."
    if not is_valid_brazilian_e164(client.telefone_e164):
        return "Telefone inválido. Corrija o cadastro antes de incluir o cliente em uma campanha."
    if client.retencao_promocional:
        return "Contato promocional em retenção. Revise a conversa antes de enviar."
    has_pending = (
        pending_open
        if pending_open is not None
        else has_open_pending(session, client.id)
    )
    if has_pending:
        return "Há uma mensagem aguardando revisão promocional para este cliente. Resolva a pendência antes da campanha."
    return None


def campaign_simulation_block_reasons(
    session: Session, clients: Sequence[Cliente]
) -> dict[uuid.UUID, str | None]:
    """Compute recipient eligibility for a list without querying per client."""
    if not clients:
        return {}
    client_ids = [client.id for client in clients]
    pending_client_ids = set(
        session.scalars(
            select(PendenciaPromocional.cliente_id).where(
                PendenciaPromocional.cliente_id.in_(client_ids),
                PendenciaPromocional.status == "PENDENTE",
            )
        )
    )
    return {
        client.id: campaign_simulation_block_reason(
            session, client, pending_open=client.id in pending_client_ids
        )
        for client in clients
    }


def create_for_incoming_message(
    session: Session,
    client_id: uuid.UUID,
    conversa_id: uuid.UUID,
    mensagem: Mensagem,
) -> PendenciaPromocional | None:
    conversation = session.scalar(
        select(Conversa).where(Conversa.id == conversa_id).with_for_update()
    )
    if conversation is None:
        return None
    prior_classification = session.scalar(
        select(ClassificacaoIA.id)
        .where(ClassificacaoIA.conversa_id == conversa_id)
        .limit(1)
    )
    handoff_states = {
        ConversationState.INTERESSE_DETECTADO.value,
        ConversationState.AGUARDANDO_HUMANO.value,
        ConversationState.ATENDIMENTO_HUMANO.value,
    }
    if prior_classification or conversation.estado in handoff_states:
        return None
    pending = PendenciaPromocional(cliente_id=client_id, conversa_id=conversa_id, mensagem_id=mensagem.id, status="PENDENTE", motivo="MENSAGEM_RECEBIDA_AGUARDANDO_AVALIACAO")
    session.add(pending)
    session.add(HistoricoEvento(conversa_id=conversa_id, evento="SUSPENSAO_PROMOCIONAL_MENSAGEM_RECEBIDA", origem="SISTEMA", detalhes="mensagem de entrada aguarda avaliação administrativa"))
    return pending


def resolve_for_classification(session: Session, mensagem_id: uuid.UUID | None, category: str, reviewer_id: uuid.UUID, justification: str | None) -> bool:
    if mensagem_id is None:
        return False
    pending = session.scalar(select(PendenciaPromocional).where(PendenciaPromocional.mensagem_id == mensagem_id, PendenciaPromocional.status == "PENDENTE").with_for_update())
    if pending is None:
        return False
    pending.status = "BLOQUEADA" if category == "NAO_CONTATAR" else "RESOLVIDA"
    pending.resolvida_em = datetime.now(UTC)
    pending.responsavel_id = reviewer_id
    pending.justificativa = justification
    event = "SUSPENSAO_PROMOCIONAL_BLOQUEIO_CONFIRMADO" if category == "NAO_CONTATAR" else "SUSPENSAO_PROMOCIONAL_RESOLVIDA"
    session.add(HistoricoEvento(conversa_id=pending.conversa_id, evento=event, origem="USUARIO", responsavel_id=reviewer_id, detalhes=justification))
    return True


def resolve_safe_classification_pending(
    session: Session, mensagem_id: uuid.UUID, category: str
) -> bool:
    """Clear a campaign-response hold when triage yields an actionable outcome."""
    if category not in {
        "INTERESSADO",
        "SOLICITOU_HUMANO",
        "SEM_INTERESSE",
        "NAO_CONTATAR",
    }:
        return False
    pending = session.scalar(
        select(PendenciaPromocional)
        .where(
            PendenciaPromocional.mensagem_id == mensagem_id,
            PendenciaPromocional.status == "PENDENTE",
        )
        .with_for_update()
    )
    if pending is None:
        return False
    now = datetime.now(UTC)
    is_opt_out = category == "NAO_CONTATAR"
    pending.status = "BLOQUEADA" if is_opt_out else "RESOLVIDA"
    pending.resolvida_em = now
    event = (
        "SUSPENSAO_PROMOCIONAL_BLOQUEIO_CONFIRMADO"
        if is_opt_out
        else "SUSPENSAO_PROMOCIONAL_RESOLVIDA"
    )
    session.add(
        HistoricoEvento(
            conversa_id=pending.conversa_id,
            evento=event,
            origem="IA",
            detalhes=f"classificacao={category}; resolucao_automatica_segura",
        )
    )
    return True


def resolve_followup_message_pending(
    session: Session, mensagem_id: uuid.UUID
) -> bool:
    """Close a stale hold created for a message after the campaign triage."""
    pending = session.scalar(
        select(PendenciaPromocional)
        .where(
            PendenciaPromocional.mensagem_id == mensagem_id,
            PendenciaPromocional.status == "PENDENTE",
        )
        .with_for_update()
    )
    if pending is None:
        return False
    pending.status = "RESOLVIDA"
    pending.resolvida_em = datetime.now(UTC)
    session.add(
        HistoricoEvento(
            conversa_id=pending.conversa_id,
            evento="SUSPENSAO_PROMOCIONAL_RESOLVIDA",
            origem="SISTEMA",
            detalhes="mensagem de continuidade após classificação inicial da campanha",
        )
    )
    return True


def reconcile_existing_classification_pendings(session: Session) -> int:
    """Repair old holds created for safe first replies or later chat messages."""
    pending_rows = session.execute(
        select(PendenciaPromocional, Mensagem.created_at)
        .join(Mensagem, Mensagem.id == PendenciaPromocional.mensagem_id)
        .where(PendenciaPromocional.status == "PENDENTE")
        .order_by(PendenciaPromocional.created_at)
    ).all()
    first_classifications: dict[uuid.UUID, tuple[uuid.UUID, datetime, str] | None] = {}
    resolved = 0
    for pending, pending_message_created_at in pending_rows:
        if pending.conversa_id not in first_classifications:
            first = session.execute(
                select(ClassificacaoIA.mensagem_id, Mensagem.created_at, ClassificacaoIA.categoria)
                .join(Mensagem, Mensagem.id == ClassificacaoIA.mensagem_id)
                .where(
                    ClassificacaoIA.conversa_id == pending.conversa_id,
                    Mensagem.direcao == "ENTRADA",
                )
                .order_by(Mensagem.created_at, ClassificacaoIA.created_at)
                .limit(1)
            ).first()
            first_classifications[pending.conversa_id] = (
                (first[0], first[1], first[2]) if first else None
            )
        first = first_classifications[pending.conversa_id]
        if first is None:
            continue

        session.scalar(
            select(Conversa)
            .where(Conversa.id == pending.conversa_id)
            .with_for_update()
        )
        if pending.mensagem_id == first[0]:
            resolved += int(
                resolve_safe_classification_pending(session, pending.mensagem_id, first[2])
            )
        elif pending_message_created_at > first[1]:
            resolved += int(
                resolve_followup_message_pending(session, pending.mensagem_id)
            )
    return resolved
