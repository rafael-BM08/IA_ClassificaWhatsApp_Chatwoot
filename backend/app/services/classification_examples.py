"""Exemplos administrativos restritos à conversa e sem dados identificáveis."""

import re
import unicodedata
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..core.enums import InterestCategory
from ..models.entities import ClassificacaoIA, ClassificacaoRevisao, Mensagem

_SAFE_WORDS = frozenset([
    "a", "agora", "alguem", "as", "atender", "atendimento", "caixa", "chamar", "com", "compra", "comprar", "contato", "custo", "da", "das", "de", "depois", "desconto", "disponibilidade", "do", "esse", "esta", "eu", "falar", "favor", "fica", "frete", "humano", "interesse", "mais", "manda", "mensagem", "mensagens", "me", "meu", "nao", "no", "o", "oferta", "para", "pessoa", "pode", "por", "preco", "preciso", "produto", "qual", "quero", "receber", "responsavel", "saber", "sem", "sim", "sua", "tem", "tenho", "um", "uma", "valor", "vendedor", "voce",
])


def _normalized(message: str) -> str:
    folded = "".join(char for char in unicodedata.normalize("NFKD", message.casefold()) if not unicodedata.combining(char))
    return re.sub(r"[^a-z\s]", " ", folded).strip()


def _safe_generic(message: str) -> bool:
    if not 8 <= len(message) <= 120 or re.search(r"\d|@|https?://", message, re.IGNORECASE):
        return False
    words = set(_normalized(message).split())
    return bool(words) and words <= _SAFE_WORDS


def _similar(current: str, candidate: str) -> bool:
    left, right = set(_normalized(current).split()), set(_normalized(candidate).split())
    return bool(left and right) and len(left & right) / len(left | right) >= 0.8


def _supports_category(message: str, category: str) -> bool:
    normalized = _normalized(message)
    patterns = {
        InterestCategory.INTERESSADO.value: r"\b(preco|valor|quanto|custa|comprar|produto|oferta|caixa|cotacao|proposta|pedido|frete|entrega|estoque|desconto|catalogo|condicoes)\b",
        InterestCategory.SOLICITOU_HUMANO.value: r"\b(falar|conversar|transferir|encaminhar|atender|atendimento|vendedor|atendente|humano|pessoa|consultor|responsavel|comercial)\b",
        InterestCategory.SEM_INTERESSE.value: r"\b(nao quero|nao preciso|sem interesse|nao serve|nao atende|nao vou comprar|ja tenho fornecedor|nao me interessa)\b",
        InterestCategory.NAO_CONTATAR.value: r"\b(nao quero receber|nao me contat|pare|parem|remova|retire|bloqueie|cancele).{0,60}\b(mensagens?|ofertas?|propagandas?|promocoes?|contatos?|lista|envios?|anuncios?)\b",
        InterestCategory.INDEFINIDO.value: r"\b(nao sei|talvez|depois|entendi|ola|bom dia|boa tarde)\b",
    }
    return bool(re.search(patterns[category], normalized))


def corrected_examples(session: Session, conversa_id: uuid.UUID, current_message: str) -> list[tuple[str, str]]:
    """Até dois exemplos seguros, similares e revisados por administrador na mesma conversa."""
    if not _safe_generic(current_message):
        return []
    latest_revision = (
        select(
            ClassificacaoRevisao.classificacao_id,
            func.max(ClassificacaoRevisao.versao).label("versao"),
        )
        .group_by(ClassificacaoRevisao.classificacao_id)
        .subquery()
    )
    rows = session.execute(
        select(Mensagem.conteudo, ClassificacaoRevisao.categoria_corrigida)
        .join(ClassificacaoIA, ClassificacaoIA.mensagem_id == Mensagem.id)
        .join(ClassificacaoRevisao, ClassificacaoRevisao.classificacao_id == ClassificacaoIA.id)
        .join(
            latest_revision,
            (latest_revision.c.classificacao_id == ClassificacaoRevisao.classificacao_id)
            & (latest_revision.c.versao == ClassificacaoRevisao.versao),
        )
        .where(ClassificacaoRevisao.conversa_id == conversa_id, Mensagem.conversa_id == conversa_id)
        .order_by(ClassificacaoRevisao.created_at.desc())
        .limit(20)
    ).all()
    candidates: dict[str, set[str]] = {}
    texts: dict[str, str] = {}
    for message, category in rows:
        if category not in {item.value for item in InterestCategory} or not _safe_generic(message) or not _similar(current_message, message) or not _supports_category(message, category):
            continue
        key = _normalized(message)
        candidates.setdefault(key, set()).add(category)
        texts[key] = key
    return [(texts[key], next(iter(categories))) for key, categories in candidates.items() if len(categories) == 1][:2]
