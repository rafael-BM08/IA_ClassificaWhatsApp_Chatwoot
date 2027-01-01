"""Controlled, all-or-nothing cleanup of the homologation database."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from ..config import get_settings
from ..models import (
    Atendimento,
    Campanha,
    CampanhaAgendamento,
    CampanhaAgendamentoDestinatario,
    CampanhaDestinatario,
    CampanhaEvento,
    CampanhaImagem,
    CampanhaItem,
    ClassificacaoIA,
    ClassificacaoRevisao,
    Cliente,
    ConsentimentoContato,
    Conversa,
    HistoricoEvento,
    Mensagem,
    Oferta,
    PendenciaPromocional,
    Produto,
    ProdutoEstoque,
    Usuario,
    WhatsAppAutorizacao,
    WhatsAppEnvio,
    WhatsAppEvento,
)
from ..services.users import verify_password

CONFIRMATION = "EXCLUIR TODOS OS DADOS"
AUDIT_BLOCK_REASON = "Limpeza bloqueada até a proteção da auditoria e da idempotência ser validada."
ADVISORY_LOCK_KEY = 7_381_942_117

TABLES = {
    "atendimentos": Atendimento,
    "campanha_agendamento_destinatarios": CampanhaAgendamentoDestinatario,
    "campanha_agendamentos": CampanhaAgendamento,
    "campanha_destinatarios": CampanhaDestinatario,
    "campanha_eventos": CampanhaEvento,
    "campanha_itens": CampanhaItem,
    "campanha_imagens": CampanhaImagem,
    "campanhas": Campanha,
    "classificacao_revisoes": ClassificacaoRevisao,
    "classificacoes_ia": ClassificacaoIA,
    "clientes": Cliente,
    "consentimentos_contato": ConsentimentoContato,
    "conversas": Conversa,
    "historico_eventos": HistoricoEvento,
    "mensagens": Mensagem,
    "ofertas": Oferta,
    "produtos": Produto,
    "produto_estoques": ProdutoEstoque,
    "pendencias_promocionais": PendenciaPromocional,
    "whatsapp_envios": WhatsAppEnvio,
    "whatsapp_eventos": WhatsAppEvento,
    "whatsapp_autorizacoes": WhatsAppAutorizacao,
}
PRESERVED_TABLES = {"alembic_version", "usuarios", "whatsapp_auditoria_envios", "whatsapp_recibos_auditoria", "integracao_sincronizacoes"}


def _schema_tables(session: Session) -> set[str]:
    return set(inspect(session.bind).get_table_names(schema="central_av"))


def _validate_inventory(session: Session) -> list[str]:
    tables = _schema_tables(session)
    known = set(TABLES) | PRESERVED_TABLES
    return sorted(tables - known)


def _clearable_tables(session: Session) -> set[str]:
    return set(TABLES) & _schema_tables(session)


def _fk_order(session: Session, tables: set[str]) -> list[str]:
    """Return children before parents using the live FK graph."""
    inspector = inspect(session.bind)
    dependencies = {table: set() for table in tables}
    for table in tables:
        for fk in inspector.get_foreign_keys(table, schema="central_av"):
            parent = fk.get("referred_table")
            # SET NULL references are released by PostgreSQL on parent deletion.
            if parent in tables and parent != table and fk.get("options", {}).get("ondelete") != "SET NULL":
                dependencies[table].add(parent)
    order: list[str] = []
    remaining = {table: set(parents) for table, parents in dependencies.items()}
    while remaining:
        ready = sorted(table for table, parents in remaining.items() if not parents)
        if not ready:
            raise RuntimeError("ciclo de chaves estrangeiras impede a limpeza segura")
        order.extend(ready)
        for table in ready:
            remaining.pop(table)
        for parents in remaining.values():
            parents.difference_update(ready)
    return order[::-1]


def _count_query(session: Session, table: str) -> int:
    return int(session.execute(text(f'SELECT count(*) FROM central_av."{table}"')).scalar_one())


def table_counts(session: Session) -> dict[str, int]:
    return {table: _count_query(session, table) for table in sorted(_clearable_tables(session))}


def _ensure_enabled() -> None:
    settings = get_settings()
    environment = settings.environment.casefold()
    if not settings.homologation_cleanup_enabled or environment not in {"homologacao", "homologation"}:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="limpeza habilitada somente em homologação")


def preview(session: Session) -> dict[str, object]:
    _ensure_enabled()
    unknown = _validate_inventory(session)
    counts = table_counts(session)
    return {
        "environment": get_settings().environment,
        "tables_to_clear": sorted(TABLES),
        "tables_preserved": sorted(PRESERVED_TABLES),
        "unknown_tables": unknown,
        "counts": counts,
        "blocked": True,
        "blocked_reason": AUDIT_BLOCK_REASON,
    }


def execute(session: Session, *, administrator_id: str, password: str, confirmation: str) -> dict[str, object]:
    _ensure_enabled()
    if confirmation != CONFIRMATION:
        raise HTTPException(status_code=422, detail="confirmação textual inválida")
    raise HTTPException(status_code=409, detail=AUDIT_BLOCK_REASON)


def execute_disposable(session: Session, *, administrator_id: str, password: str, confirmation: str) -> dict[str, object]:
    """Execução restrita ao banco descartável dedicado; nunca chamada pela API."""
    if confirmation != CONFIRMATION:
        raise HTTPException(status_code=422, detail="confirmação textual inválida")
    session.rollback()
    with session.begin():
        identity = session.execute(text("SELECT current_database(), host(inet_server_addr()), inet_server_port()")).one()
        if identity != ("central_av_limpeza_descartavel_1045a1", "127.0.0.1", 55432):
            raise HTTPException(status_code=403, detail="banco descartável não confirmado")
        if not session.execute(text("SELECT pg_try_advisory_xact_lock(:key)"), {"key": ADVISORY_LOCK_KEY}).scalar_one():
            raise HTTPException(status_code=409, detail="já existe limpeza em andamento")
        administrator = session.get(Usuario, administrator_id)
        if administrator is None or not administrator.ativo or administrator.tipo_usuario != "ADMINISTRADOR" or not verify_password(password, administrator.senha_hash):
            raise HTTPException(status_code=403, detail="reautenticação administrativa inválida")
        unknown = _validate_inventory(session)
        if unknown:
            raise HTTPException(status_code=409, detail=f"tabelas não mapeadas: {', '.join(unknown)}")
        clearable = _clearable_tables(session)
        preserved_to_lock = (PRESERVED_TABLES - {"alembic_version"}) & _schema_tables(session)
        for table in sorted(clearable | preserved_to_lock):
            session.execute(text(f'LOCK TABLE central_av."{table}" IN ACCESS EXCLUSIVE MODE'))
        if _validate_inventory(session):
            raise HTTPException(status_code=409, detail="inventário alterado")
        missing = session.execute(text("""SELECT count(*) FROM central_av.whatsapp_envios e
            LEFT JOIN central_av.whatsapp_auditoria_envios a ON a.envio_id=e.id
            JOIN central_av.mensagens m ON m.id=e.mensagem_id
            WHERE a.envio_id IS NULL OR (a.chave,a.origem_id,a.provedor,a.estado,a.externo_id)
            IS DISTINCT FROM (e.chave,m.origem_id,e.provedor,e.estado,e.externo_id)""")).scalar_one()
        if missing:
            raise HTTPException(status_code=409, detail="auditoria de envios incompleta ou divergente")
        before = table_counts(session)
        audit_before = _count_query(session, "whatsapp_auditoria_envios")
        for table in _fk_order(session, clearable):
            session.execute(text(f'DELETE FROM central_av."{table}"'))
        after = table_counts(session)
        if any(after.values()) or _count_query(session, "whatsapp_auditoria_envios") != audit_before:
            raise RuntimeError("validação pós-limpeza falhou")
        return {"deleted": before, "remaining": after, "audit_preserved": audit_before}
