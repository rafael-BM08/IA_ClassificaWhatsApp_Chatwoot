from .enums import ConversationState

ALLOWED_TRANSITIONS: dict[ConversationState, frozenset[ConversationState]] = {
    ConversationState.PROMOCAO_ENVIADA: frozenset({ConversationState.AGUARDANDO_RESPOSTA, ConversationState.FINALIZADO, ConversationState.NAO_CONTATAR}),
    # A new individually confirmed homologation offer can reopen these
    # pre-human states for classification of the new campaign reply.
    ConversationState.AGUARDANDO_RESPOSTA: frozenset({ConversationState.PROMOCAO_ENVIADA, ConversationState.INTERESSE_DETECTADO, ConversationState.AGUARDANDO_HUMANO, ConversationState.NAO_CONTATAR, ConversationState.FINALIZADO}),
    ConversationState.INTERESSE_DETECTADO: frozenset({ConversationState.PROMOCAO_ENVIADA, ConversationState.AGUARDANDO_HUMANO, ConversationState.FINALIZADO, ConversationState.NAO_CONTATAR}),
    ConversationState.AGUARDANDO_HUMANO: frozenset({ConversationState.ATENDIMENTO_HUMANO, ConversationState.FINALIZADO, ConversationState.NAO_CONTATAR}),
    ConversationState.ATENDIMENTO_HUMANO: frozenset({ConversationState.FINALIZADO, ConversationState.NAO_CONTATAR}),
    ConversationState.FINALIZADO: frozenset({ConversationState.NAO_CONTATAR}),
    ConversationState.NAO_CONTATAR: frozenset(),
}


def can_transition(current: ConversationState, target: ConversationState) -> bool:
    return target in ALLOWED_TRANSITIONS[current]


def transition(current: ConversationState, target: ConversationState) -> ConversationState:
    if not can_transition(current, target):
        raise ValueError(f"Transição inválida: {current} -> {target}")
    return target


def apply_classification(current: ConversationState, category: str) -> ConversationState:
    """Mapeia classificação para estado, respeitando a etapa de resposta."""
    from .enums import InterestCategory

    if current == ConversationState.PROMOCAO_ENVIADA:
        current = transition(current, ConversationState.AGUARDANDO_RESPOSTA)
    target_by_category = {
        InterestCategory.INTERESSADO: ConversationState.INTERESSE_DETECTADO,
        InterestCategory.SOLICITOU_HUMANO: ConversationState.AGUARDANDO_HUMANO,
        InterestCategory.SEM_INTERESSE: ConversationState.FINALIZADO,
        InterestCategory.NAO_CONTATAR: ConversationState.NAO_CONTATAR,
    }
    target = target_by_category.get(category)
    if target is None or target == current:
        return current
    return transition(current, target)

