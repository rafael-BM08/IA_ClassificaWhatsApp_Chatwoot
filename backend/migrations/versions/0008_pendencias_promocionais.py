"""Cria pendências promocionais para mensagens recebidas."""

import sqlalchemy as sa
from alembic import op

revision = "0008_pendencias_promocionais"
down_revision = "0007_retencao_promocional"
branch_labels = None
depends_on = None
SCHEMA = "central_av"


def upgrade() -> None:
    op.create_table(
        "pendencias_promocionais",
        sa.Column("id", sa.UUID(), primary_key=True, nullable=False),
        sa.Column("cliente_id", sa.UUID(), sa.ForeignKey(f"{SCHEMA}.clientes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("conversa_id", sa.UUID(), sa.ForeignKey(f"{SCHEMA}.conversas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("mensagem_id", sa.UUID(), sa.ForeignKey(f"{SCHEMA}.mensagens.id", ondelete="CASCADE"), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="PENDENTE"),
        sa.Column("motivo", sa.String(length=120), nullable=False, server_default="MENSAGEM_RECEBIDA_AGUARDANDO_AVALIACAO"),
        sa.Column("resolvida_em", sa.DateTime(timezone=True)),
        sa.Column("responsavel_id", sa.UUID(), sa.ForeignKey(f"{SCHEMA}.usuarios.id", ondelete="SET NULL")),
        sa.Column("justificativa", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("mensagem_id", name="uq_pendencias_promocionais_mensagem"),
        schema=SCHEMA,
    )
    op.create_index("ix_pendencias_promocionais_cliente_status", "pendencias_promocionais", ["cliente_id", "status"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_pendencias_promocionais_cliente_status", table_name="pendencias_promocionais", schema=SCHEMA)
    op.drop_table("pendencias_promocionais", schema=SCHEMA)
