"""Prévia e execução condicionada da limpeza de homologação.

O modo padrão é somente leitura. A execução exige relatório da mesma seleção,
backup PostgreSQL válido, revisão Alembic esperada e confirmação inequívoca.
"""

import argparse
import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import delete, inspect, select, text

from app.db.session import SessionLocal, engine
from app.models import (
    Atendimento,
    Campanha,
    CampanhaDestinatario,
    CampanhaItem,
    ClassificacaoIA,
    ClassificacaoRevisao,
    Cliente,
    Conversa,
    HistoricoEvento,
    Mensagem,
    Oferta,
    Produto,
    Usuario,
)

EXPECTED_ALEMBIC = "0004_revisao_classificacoes"
CONFIRMATION = "EXCLUIR-9-CAMPANHAS"
TARGET_CAMPAIGNS = {
    UUID("e687557d-a3a1-4983-8241-6c2bebe27f98"): "Super Black Friday",
    UUID("e0b21a79-84a3-441b-8291-81fa623ebc98"): "Super Black Friday 2",
    UUID("e31966a6-ad07-4c2e-95af-cbcbc9093777"): "TESTE 1",
    UUID("604e5480-936b-4b96-aaeb-780812f23e31"): "TESTE 2",
    UUID("11115d7f-bb57-4f03-88a8-be14414dbccd"): "TESTE 4",
    UUID("8abf103a-ef1f-4374-bdf9-186d845056aa"): "TESTE 5",
    UUID("3eaff988-0ef5-41df-ab2b-7972b4aaf814"): "TESTE 6",
    UUID("41c0364d-c003-4181-aa12-22efebab7dfa"): "Teste 8",
    UUID("0da0886a-b149-46b5-88e6-d63e8b60f6db"): "TESTE 9",
}
KNOWN_HOMOLOGATION_CONVERSATIONS = [
    UUID("75d181f3-94f5-4f3e-a0b3-2fc6bbb4257b"),
    UUID("a4ee9b25-76ea-4ecd-ab81-0a2cb7aad880"),
    UUID("fa55863c-33be-46ad-9b1a-23b0a37dfe8d"),
    UUID("6134f867-4723-4f49-90d3-9bae5c7f6407"),
    UUID("39c5c261-2c88-4ee6-9202-b6c90c63d882"),
    UUID("4657fa94-9309-470d-a490-1538d983b996"),
    UUID("c5ba6235-ab57-4434-abfc-bd1eaed15090"),
    UUID("21d6b0b2-5c0e-4f49-9251-7d245f309640"),
    UUID("e3e31f25-ecf8-489b-9e20-20e1e8375204"),
    UUID("9adb2ba6-1b53-46f4-908f-2059142ad6a3"),
]
PROTECTED_MODELS = {"usuarios": Usuario, "clientes": Cliente, "produtos": Produto, "ofertas": Oferta}


def _message_ids_to_delete(
    messages_in_deletable_conversations: list[Mensagem],
    messages_in_preserved_conversations: list[Mensagem],
) -> set[UUID]:
    """Retorna todas as mensagens removidas pela seleção, inclusive por cascata."""
    return {
        message.id
        for message in (
            messages_in_deletable_conversations + messages_in_preserved_conversations
        )
    }


def _table_counts(session) -> dict[str, int]:
    models = {"campanhas": Campanha, "campanha_itens": CampanhaItem, "campanha_destinatarios": CampanhaDestinatario, "conversas": Conversa, "mensagens": Mensagem, "classificacoes_ia": ClassificacaoIA, "atendimentos": Atendimento, "historico_eventos": HistoricoEvento, **PROTECTED_MODELS}
    result = {name: len(session.scalars(select(model)).all()) for name, model in models.items()}
    result["classificacao_revisoes"] = len(session.scalars(select(ClassificacaoRevisao)).all()) if inspect(engine).has_table("classificacao_revisoes", schema="central_av") else 0
    return result


def _foreign_keys() -> dict[str, list[dict[str, object]]]:
    inspector = inspect(engine)
    tables = ("campanhas", "campanha_itens", "campanha_destinatarios", "conversas", "mensagens", "classificacoes_ia", "classificacao_revisoes", "atendimentos", "historico_eventos")
    result = {}
    for table in tables:
        if inspector.has_table(table, schema="central_av"):
            result[table] = [{"name": fk.get("name"), "columns": fk.get("constrained_columns"), "referred_table": fk.get("referred_table"), "referred_columns": fk.get("referred_columns"), "ondelete": (fk.get("options") or {}).get("ondelete")} for fk in inspector.get_foreign_keys(table, schema="central_av")]
    return result


def _selected_ids(values: list[UUID] | None) -> list[UUID]:
    selected = values or list(TARGET_CAMPAIGNS)
    return list(dict.fromkeys(selected))


def _build_report(session, selected: list[UUID], integral: bool = False, selected_conversations: list[UUID] | None = None) -> dict[str, object]:
    campaigns = session.scalars(select(Campanha).where(Campanha.id.in_(selected)).order_by(Campanha.created_at)).all()
    by_id = {campaign.id: campaign for campaign in campaigns}
    missing = [str(identifier) for identifier in selected if identifier not in by_id]
    name_warnings = [{"id": str(identifier), "esperado": TARGET_CAMPAIGNS.get(identifier), "encontrado": by_id[identifier].nome} for identifier in selected if identifier in by_id and identifier in TARGET_CAMPAIGNS and by_id[identifier].nome != TARGET_CAMPAIGNS[identifier] and by_id[identifier].nome.strip() == TARGET_CAMPAIGNS[identifier].strip()]
    wrong_names = [{"id": str(identifier), "esperado": TARGET_CAMPAIGNS.get(identifier), "encontrado": by_id[identifier].nome} for identifier in selected if identifier in by_id and identifier in TARGET_CAMPAIGNS and by_id[identifier].nome.strip() != TARGET_CAMPAIGNS[identifier].strip()]
    items = session.scalars(select(CampanhaItem).where(CampanhaItem.campanha_id.in_(selected))).all()
    recipients = session.scalars(select(CampanhaDestinatario).where(CampanhaDestinatario.campanha_id.in_(selected))).all()
    messages = session.scalars(select(Mensagem).where(Mensagem.campanha_id.in_(selected))).all()
    conversation_ids = {message.conversa_id for message in messages}
    conversations = session.scalars(select(Conversa).where(Conversa.id.in_(conversation_ids))).all() if conversation_ids else []
    preserved_conversations = []
    deletable_conversations = []
    explicit_conversations = set(selected_conversations or [])
    for conversation in conversations:
        conversation_messages = session.scalars(select(Mensagem).where(Mensagem.conversa_id == conversation.id)).all()
        shared = [message for message in conversation_messages if message.campanha_id not in selected]
        if integral and conversation.id in explicit_conversations:
            deletable_conversations.append({"id": str(conversation.id), "mensagens_total": len(conversation_messages), "mensagens_fora_do_escopo": len(shared)})
        else:
            (preserved_conversations if shared else deletable_conversations).append({"id": str(conversation.id), "mensagens_total": len(conversation_messages), "mensagens_fora_do_escopo": len(shared)})
    if integral:
        existing_ids = {conversation.id for conversation in conversations}
        missing_conversations = [str(identifier) for identifier in explicit_conversations - existing_ids]
        unexpected_campaign_conversations = [str(conversation.id) for conversation in conversations if conversation.id not in explicit_conversations]
        conversation_blockers = missing_conversations + ([f"conversas de campanha fora da seleção integral: {unexpected_campaign_conversations}"] if unexpected_campaign_conversations else [])
    else:
        conversation_blockers = []
    deletable_ids = [UUID(item["id"]) for item in deletable_conversations]
    preserved_ids = [UUID(item["id"]) for item in preserved_conversations]
    revisions = session.scalars(select(ClassificacaoRevisao).where(ClassificacaoRevisao.conversa_id.in_(deletable_ids))).all() if deletable_ids and inspect(engine).has_table("classificacao_revisoes", schema="central_av") else []
    classifications = session.scalars(select(ClassificacaoIA).where(ClassificacaoIA.conversa_id.in_(deletable_ids))).all() if deletable_ids else []
    attendances = session.scalars(select(Atendimento).where(Atendimento.conversa_id.in_(deletable_ids))).all() if deletable_ids else []
    events = session.scalars(select(HistoricoEvento).where(HistoricoEvento.conversa_id.in_(deletable_ids))).all() if deletable_ids else []
    messages_in_deletable_conversations = session.scalars(select(Mensagem).where(Mensagem.conversa_id.in_(deletable_ids))).all() if deletable_ids else []
    messages_in_preserved_conversations = [message for message in messages if message.conversa_id in set(preserved_ids)]
    messages_to_delete = len(_message_ids_to_delete(messages_in_deletable_conversations, messages_in_preserved_conversations))
    preserved_dependencies = {"classificacoes_ia": len(session.scalars(select(ClassificacaoIA).where(ClassificacaoIA.conversa_id.in_(preserved_ids))).all()) if preserved_ids else 0, "classificacao_revisoes": len(session.scalars(select(ClassificacaoRevisao).where(ClassificacaoRevisao.conversa_id.in_(preserved_ids))).all()) if preserved_ids and inspect(engine).has_table("classificacao_revisoes", schema="central_av") else 0, "atendimentos": len(session.scalars(select(Atendimento).where(Atendimento.conversa_id.in_(preserved_ids))).all()) if preserved_ids else 0, "historico_eventos": len(session.scalars(select(HistoricoEvento).where(HistoricoEvento.conversa_id.in_(preserved_ids))).all()) if preserved_ids else 0}
    dependencies = {"campanha_itens": len(items), "campanha_destinatarios": len(recipients), "mensagens_de_campanha": len(messages), "mensagens_a_excluir": messages_to_delete, "conversas_relacionadas": len(conversations), "conversas_excluiveis": len(deletable_conversations), "conversas_preservadas_por_compartilhamento": len(preserved_conversations), "classificacoes_ia": len(classifications), "classificacao_revisoes": len(revisions), "atendimentos": len(attendances), "historico_eventos": len(events)}
    campaigns_data = [{"id": str(campaign.id), "nome": campaign.nome, "status": campaign.status, "created_at": campaign.created_at.isoformat(), "selecionada": True} for campaign in campaigns]
    fingerprint_data = {"campaigns": campaigns_data, "dependencies": dependencies, "selected": [str(identifier) for identifier in selected], "selected_conversations": [str(identifier) for identifier in (selected_conversations or [])]}
    fingerprint = hashlib.sha256(json.dumps(fingerprint_data, sort_keys=True).encode()).hexdigest()
    return {"generated_at": datetime.now(UTC).isoformat(), "mode": "INTEGRAL_HOMOLOGACAO" if integral else "PREVIEW", "expected_alembic": EXPECTED_ALEMBIC, "selected_campaign_ids": [str(identifier) for identifier in selected], "selected_conversation_ids": [str(identifier) for identifier in (selected_conversations or [])], "campaigns": campaigns_data, "missing_ids": missing, "name_warnings": name_warnings, "name_divergences": wrong_names, "dependencies": dependencies, "preserved_conversations": preserved_conversations, "preserved_conversation_dependencies": preserved_dependencies, "foreign_keys": _foreign_keys(), "protected_counts": {name: _table_counts(session)[name] for name in PROTECTED_MODELS}, "current_counts": _table_counts(session), "predicted_counts": {"campanhas": max(0, _table_counts(session)["campanhas"] - len(campaigns)), "campanha_itens": max(0, _table_counts(session)["campanha_itens"] - len(items)), "campanha_destinatarios": max(0, _table_counts(session)["campanha_destinatarios"] - len(recipients)), "mensagens": max(0, _table_counts(session)["mensagens"] - messages_to_delete), "conversas": max(0, _table_counts(session)["conversas"] - len(deletable_conversations)), "classificacoes_ia": max(0, _table_counts(session)["classificacoes_ia"] - len(classifications)), "classificacao_revisoes": max(0, _table_counts(session)["classificacao_revisoes"] - len(revisions)), "atendimentos": max(0, _table_counts(session)["atendimentos"] - len(attendances)), "historico_eventos": max(0, _table_counts(session)["historico_eventos"] - len(events))}, "fingerprint": fingerprint, "blockers": missing + wrong_names + conversation_blockers + (["conversas compartilhadas preservadas; exclusão parcial de conversas bloqueada"] if preserved_conversations and not integral else []), "deletions_performed": 0}


def _valid_backup(path: Path) -> bool:
    if not path.is_file() or path.stat().st_size == 0:
        return False
    return subprocess.run(["pg_restore", "--list", str(path)], capture_output=True, text=True, check=False).returncode == 0


def _current_alembic(session) -> str | None:
    return session.scalar(text("SELECT version_num FROM central_av.alembic_version LIMIT 1"))


def _execute(session, report: dict[str, object], backup: Path, confirmation: str, integral: bool) -> None:
    if confirmation != CONFIRMATION:
        raise RuntimeError("confirmação inválida")
    if report["blockers"]:
        raise RuntimeError(f"prévia possui impedimentos: {report['blockers']}")
    if not _valid_backup(backup):
        raise RuntimeError("backup ausente, vazio ou inválido")
    if _current_alembic(session) != EXPECTED_ALEMBIC:
        raise RuntimeError("revisão Alembic divergente")
    selected = [UUID(identifier) for identifier in report["selected_campaign_ids"]]
    conversation_ids = [UUID(identifier) for identifier in report.get("selected_conversation_ids", [])]
    current = _build_report(session, selected, integral=integral, selected_conversations=conversation_ids)
    if current["fingerprint"] != report["fingerprint"]:
        raise RuntimeError("base divergente da prévia aprovada")
    preserved_ids = [UUID(item["id"]) for item in current["preserved_conversations"]]
    all_conversation_ids = {
        UUID(identifier) for identifier in current["selected_conversation_ids"]
    } - set(preserved_ids)
    expected_counts = report["predicted_counts"]
    session.rollback()
    with session.begin():
        if all_conversation_ids:
            session.execute(delete(ClassificacaoRevisao).where(ClassificacaoRevisao.conversa_id.in_(all_conversation_ids)))
            session.execute(delete(ClassificacaoIA).where(ClassificacaoIA.conversa_id.in_(all_conversation_ids)))
            session.execute(delete(HistoricoEvento).where(HistoricoEvento.conversa_id.in_(all_conversation_ids)))
            session.execute(delete(Atendimento).where(Atendimento.conversa_id.in_(all_conversation_ids)))
            session.execute(delete(Mensagem).where(Mensagem.conversa_id.in_(all_conversation_ids)))
            session.execute(delete(Conversa).where(Conversa.id.in_(all_conversation_ids)))
        session.execute(delete(Mensagem).where(Mensagem.campanha_id.in_(selected)))
        session.execute(delete(CampanhaDestinatario).where(CampanhaDestinatario.campanha_id.in_(selected)))
        session.execute(delete(CampanhaItem).where(CampanhaItem.campanha_id.in_(selected)))
        session.execute(delete(Campanha).where(Campanha.id.in_(selected)))
        actual_counts = _table_counts(session)
        operational_tables = (
            "campanhas",
            "campanha_itens",
            "campanha_destinatarios",
            "conversas",
            "mensagens",
            "classificacoes_ia",
            "classificacao_revisoes",
            "atendimentos",
            "historico_eventos",
        )
        if any(actual_counts[name] != expected_counts[name] for name in operational_tables):
            raise RuntimeError(
                f"contagens pós-exclusão divergentes: esperadas={expected_counts}, "
                f"atuais={actual_counts}"
            )
        if any(
            actual_counts[name] != report["protected_counts"][name]
            for name in PROTECTED_MODELS
        ):
            raise RuntimeError("contagem de tabela protegida foi alterada")


def main() -> None:
    parser = argparse.ArgumentParser(description="Limpeza controlada de campanhas de homologação")
    parser.add_argument("--mode", choices=("preview", "execute"), default="preview")
    parser.add_argument("--campaign-id", action="append", type=UUID, help="subconjunto explicitamente informado; por padrão usa os nove UUIDs autorizados")
    parser.add_argument("--conversation-id", action="append", type=UUID, help="conversa explicitamente selecionada para --integral")
    parser.add_argument("--integral", action="store_true", help="limpeza integral de homologação; exige exatamente dez conversas")
    parser.add_argument("--output", type=Path, help="salva a prévia em JSON")
    parser.add_argument("--preview", type=Path, help="JSON de prévia aprovada, obrigatório em execute")
    parser.add_argument("--backup", type=Path, help="backup custom format validado, obrigatório em execute")
    parser.add_argument("--confirm", default="")
    args = parser.parse_args()
    selected = _selected_ids(args.campaign_id)
    conversation_ids = list(dict.fromkeys(args.conversation_id or (KNOWN_HOMOLOGATION_CONVERSATIONS if args.integral else [])))
    if args.integral and len(conversation_ids) != 10:
        raise SystemExit("--integral exige exatamente dez --conversation-id")
    with SessionLocal() as session:
        report = _build_report(session, selected, integral=args.integral, selected_conversations=conversation_ids)
        if args.mode == "execute":
            if not args.integral:
                raise SystemExit("execute bloqueado: use --integral")
            if not args.preview or not args.preview.is_file():
                raise SystemExit("execute bloqueado: informe --preview")
            approved = json.loads(args.preview.read_text())
            _execute(session, approved, args.backup or Path(""), args.confirm, integral=True)
            report = {**_build_report(session, selected, integral=True, selected_conversations=conversation_ids), "mode": "EXECUTE", "deletions_performed": 1}
        encoded = json.dumps(report, ensure_ascii=False, indent=2, default=str)
        if args.output:
            args.output.write_text(encoded + "\n")
        print(encoded)


if __name__ == "__main__":
    main()
