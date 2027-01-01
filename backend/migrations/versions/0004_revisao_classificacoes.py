"""Adiciona auditoria de revisões humanas de classificações."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004_revisao_classificacoes"
down_revision = "0003_autenticacao_usuarios"
branch_labels = None
depends_on = None
SCHEMA = "central_av"


def upgrade() -> None:
    op.create_table(
        "classificacao_revisoes",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("classificacao_id", postgresql.UUID(as_uuid=True), sa.ForeignKey(f"{SCHEMA}.classificacoes_ia.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("conversa_id", postgresql.UUID(as_uuid=True), sa.ForeignKey(f"{SCHEMA}.conversas.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("categoria_original", sa.String(32), nullable=False),
        sa.Column("categoria_corrigida", sa.String(32), nullable=False),
        sa.Column("justificativa", sa.Text),
        sa.Column("encaminhar_humano", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("responsavel_id", postgresql.UUID(as_uuid=True), sa.ForeignKey(f"{SCHEMA}.usuarios.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        schema=SCHEMA,
    )
    op.create_check_constraint("ck_classificacao_revisoes_categoria", "classificacao_revisoes", "categoria_corrigida IN ('INTERESSADO', 'SEM_INTERESSE', 'SOLICITOU_HUMANO', 'NAO_CONTATAR', 'INDEFINIDO')", schema=SCHEMA)
    op.create_index("ix_classificacao_revisoes_conversa_data", "classificacao_revisoes", ["conversa_id", "created_at"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_classificacao_revisoes_conversa_data", table_name="classificacao_revisoes", schema=SCHEMA)
    op.drop_constraint("ck_classificacao_revisoes_categoria", "classificacao_revisoes", schema=SCHEMA, type_="check")
    op.drop_table("classificacao_revisoes", schema=SCHEMA)
