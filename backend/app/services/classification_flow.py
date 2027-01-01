"""Persistência compartilhada da classificação assistida, sem alterar o classificador."""

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from ..config import Settings
from ..core.enums import ConversationState, InterestCategory
from ..core.state_machine import apply_classification
from ..integrations.ai.ollama import OllamaClassifier
from ..models import ClassificacaoIA, Cliente, Conversa, HistoricoEvento, Mensagem
from .classification import decide as decide_classification
from .classification_examples import corrected_examples
from .curated_classification_examples import curated_examples
from .pendencias_promocionais import resolve_safe_classification_pending


def _classification_context(
    session: Session, conversa: Conversa, mensagem: Mensagem
) -> str:
    campaign_message = session.scalar(
        select(Mensagem)
        .where(
            Mensagem.conversa_id == conversa.id,
            Mensagem.campanha_id.is_not(None),
            Mensagem.direcao == "SAIDA",
        )
        .order_by(desc(Mensagem.created_at))
        .limit(1)
    )
    recent = list(
        session.scalars(
            select(Mensagem)
            .where(Mensagem.conversa_id == conversa.id)
            .order_by(desc(Mensagem.created_at))
            .limit(5)
        )
    )
    lines = [
        f"Campanha: {'presente' if campaign_message else 'não disponível'}",
        f"Estado: {conversa.estado}",
    ]
    if campaign_message:
        lines.append(f"Mensagem promocional: {campaign_message.conteudo[:2000]}")
    if len(recent) > 1:
        lines.append("Histórico recente:")
        for item in reversed(recent):
            if item.id != mensagem.id:
                lines.append(f"- {item.direcao}: {item.conteudo[:500]}")
    return "\n".join(lines)


async def classify_persisted(
    session: Session,
    conversa: Conversa,
    mensagem: Mensagem,
    settings: Settings,
    *,
    keep_state: bool = False,
    commit: bool = True,
) -> ClassificacaoIA:
    conversa_id = conversa.id
    context = _classification_context(session, conversa, mensagem)
    examples = corrected_examples(session, conversa_id, mensagem.conteudo)
    examples.extend(curated_examples(mensagem.conteudo, context))
    result = await decide_classification(
        mensagem.conteudo,
        context,
        examples,
        OllamaClassifier(
            settings.ollama_endpoint, settings.ollama_model, settings.ollama_timeout
        ),
    )
    session.refresh(conversa, with_for_update=True)
    decision = result
    result = decision.classification
    classificacao = ClassificacaoIA(
        conversa_id=conversa_id,
        mensagem_id=mensagem.id,
        categoria=result.category.value,
        resposta_bruta=result.raw_response,
        requer_revisao=result.needs_human_review
        or decision.provisional_promotional_hold,
    )
    session.add(classificacao)
    resolve_safe_classification_pending(
        session, mensagem.id, result.category.value
    )
    cliente = session.get(Cliente, conversa.cliente_id)
    if result.category == InterestCategory.NAO_CONTATAR:
        if cliente:
            cliente.bloqueado = True
            cliente.retencao_promocional = False
            cliente.retencao_classificacao_id = None
    elif decision.provisional_promotional_hold and cliente and not cliente.bloqueado:
        session.flush()
        cliente.retencao_promocional = True
        cliente.retencao_classificacao_id = classificacao.id
        session.add(
            HistoricoEvento(
                conversa_id=conversa_id,
                evento="RETENCAO_PROMOCIONAL_SUSPEITA",
                origem="IA",
                detalhes="indício de descadastramento; revisão administrativa necessária",
            )
        )
    current_state = ConversationState(conversa.estado)
    safety_override = result.category in {
        InterestCategory.SEM_INTERESSE,
        InterestCategory.NAO_CONTATAR,
    }
    preserve_active_service = (
        keep_state
        and current_state == ConversationState.ATENDIMENTO_HUMANO
        and not safety_override
    )
    preserve_terminal = (
        current_state == ConversationState.NAO_CONTATAR
        or (
            current_state == ConversationState.FINALIZADO
            and result.category != InterestCategory.NAO_CONTATAR
        )
    )
    if not preserve_active_service and not preserve_terminal:
        try:
            conversa.estado = apply_classification(
                current_state, result.category
            )
        except ValueError:
            classificacao.requer_revisao = True
    session.add(
        HistoricoEvento(
            conversa_id=conversa_id,
            evento="CLASSIFICACAO_IA",
            origem="IA",
            detalhes=result.category.value,
        )
    )
    if commit:
        session.commit()
        session.refresh(classificacao)
    else:
        session.flush()
    return classificacao
