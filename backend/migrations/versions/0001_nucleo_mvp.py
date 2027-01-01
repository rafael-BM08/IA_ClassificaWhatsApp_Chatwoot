"""Cria o schema central_av e as tabelas do núcleo do MVP."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_nucleo_mvp"
down_revision = None
branch_labels = None
depends_on = None

SCHEMA = "central_av"
UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.execute(sa.text("CREATE SCHEMA IF NOT EXISTS central_av"))
    op.create_table("usuarios", sa.Column("id", UUID, primary_key=True), sa.Column("nome", sa.String(160), nullable=False), sa.Column("email", sa.String(320), nullable=False, unique=True), sa.Column("ativo", sa.Boolean, nullable=False, server_default=sa.true()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), schema=SCHEMA)
    op.create_table("clientes", sa.Column("id", UUID, primary_key=True), sa.Column("nome", sa.String(160), nullable=False), sa.Column("identificador_externo", sa.String(160), unique=True), sa.Column("bloqueado", sa.Boolean, nullable=False, server_default=sa.false()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), schema=SCHEMA)
    op.create_table("conversas", sa.Column("id", UUID, primary_key=True), sa.Column("cliente_id", UUID, sa.ForeignKey(f"{SCHEMA}.clientes.id", ondelete="RESTRICT"), nullable=False), sa.Column("estado", sa.String(32), nullable=False), sa.Column("vendedor_id", UUID, sa.ForeignKey(f"{SCHEMA}.usuarios.id", ondelete="SET NULL")), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), schema=SCHEMA)
    op.create_index("ix_conversas_estado_atualizacao", "conversas", ["estado", "updated_at"], schema=SCHEMA)
    op.create_table("mensagens", sa.Column("id", UUID, primary_key=True), sa.Column("conversa_id", UUID, sa.ForeignKey(f"{SCHEMA}.conversas.id", ondelete="CASCADE"), nullable=False), sa.Column("origem_id", sa.String(240), nullable=False, unique=True), sa.Column("direcao", sa.String(16), nullable=False), sa.Column("conteudo", sa.Text, nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), schema=SCHEMA)
    op.create_index("ix_mensagens_conversa_criacao", "mensagens", ["conversa_id", "created_at"], schema=SCHEMA)
    op.create_table("atendimentos", sa.Column("id", UUID, primary_key=True), sa.Column("conversa_id", UUID, sa.ForeignKey(f"{SCHEMA}.conversas.id", ondelete="CASCADE"), nullable=False), sa.Column("vendedor_id", UUID, sa.ForeignKey(f"{SCHEMA}.usuarios.id", ondelete="SET NULL")), sa.Column("assumido_em", sa.DateTime(timezone=True)), sa.Column("finalizado_em", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), schema=SCHEMA)
    op.create_table("campanhas", sa.Column("id", UUID, primary_key=True), sa.Column("nome", sa.String(160), nullable=False), sa.Column("mensagem", sa.Text, nullable=False), sa.Column("ativa", sa.Boolean, nullable=False, server_default=sa.false()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), schema=SCHEMA)
    op.create_table("campanha_destinatarios", sa.Column("id", UUID, primary_key=True), sa.Column("campanha_id", UUID, sa.ForeignKey(f"{SCHEMA}.campanhas.id", ondelete="CASCADE"), nullable=False), sa.Column("cliente_id", UUID, sa.ForeignKey(f"{SCHEMA}.clientes.id", ondelete="RESTRICT"), nullable=False), sa.Column("enviado_em", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.UniqueConstraint("campanha_id", "cliente_id", name="uq_campanha_cliente"), schema=SCHEMA)
    op.create_table("classificacoes_ia", sa.Column("id", UUID, primary_key=True), sa.Column("conversa_id", UUID, sa.ForeignKey(f"{SCHEMA}.conversas.id", ondelete="CASCADE"), nullable=False), sa.Column("mensagem_id", UUID, sa.ForeignKey(f"{SCHEMA}.mensagens.id", ondelete="SET NULL")), sa.Column("categoria", sa.String(32), nullable=False), sa.Column("resposta_bruta", sa.Text), sa.Column("requer_revisao", sa.Boolean, nullable=False, server_default=sa.true()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), schema=SCHEMA)
    op.create_table("historico_eventos", sa.Column("id", UUID, primary_key=True), sa.Column("conversa_id", UUID, sa.ForeignKey(f"{SCHEMA}.conversas.id", ondelete="CASCADE"), nullable=False), sa.Column("evento", sa.String(64), nullable=False), sa.Column("origem", sa.String(32), nullable=False), sa.Column("responsavel_id", UUID, sa.ForeignKey(f"{SCHEMA}.usuarios.id", ondelete="SET NULL")), sa.Column("detalhes", sa.Text), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), schema=SCHEMA)
    op.create_table("consentimentos_contato", sa.Column("id", UUID, primary_key=True), sa.Column("cliente_id", UUID, sa.ForeignKey(f"{SCHEMA}.clientes.id", ondelete="CASCADE"), nullable=False), sa.Column("permitido", sa.Boolean, nullable=False), sa.Column("origem", sa.String(64), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), schema=SCHEMA)
    op.create_index("ix_consentimentos_cliente_data", "consentimentos_contato", ["cliente_id", "created_at"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_consentimentos_cliente_data", table_name="consentimentos_contato", schema=SCHEMA)
    for table in ("consentimentos_contato", "historico_eventos", "classificacoes_ia", "campanha_destinatarios", "campanhas", "atendimentos", "mensagens", "conversas", "clientes", "usuarios"):
        op.drop_table(table, schema=SCHEMA)
    op.execute(sa.text("DROP SCHEMA IF EXISTS central_av"))

