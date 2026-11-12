from ..core.enums import ConversationState, InterestCategory
from ..core.state_machine import transition


def state_for_classification(category: InterestCategory) -> ConversationState | None:
    return {
        InterestCategory.INTERESSADO: ConversationState.INTERESSE_DETECTADO,
        InterestCategory.SOLICITOU_HUMANO: ConversationState.AGUARDANDO_HUMANO,
        InterestCategory.NAO_CONTATAR: ConversationState.NAO_CONTATAR,
    }.get(category)


def apply_classification(current: ConversationState, category: InterestCategory) -> ConversationState:
    target = state_for_classification(category)
    if target is None:
        return current
    return transition(current, target)

