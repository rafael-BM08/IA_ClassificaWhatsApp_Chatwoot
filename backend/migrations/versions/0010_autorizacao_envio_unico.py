"""Autorização limitada para uma única resposta WhatsApp Web."""

import sqlalchemy as sa
from alembic import op

revision = "0010_autorizacao_envio_unico"
down_revision = "0009_whatsapp_homologacao"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_autorizacoes",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("conversa_id", sa.UUID(), sa.ForeignKey("central_av.conversas.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("vendedor_id", sa.UUID(), sa.ForeignKey("central_av.usuarios.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("destinatario_e164", sa.String(20), nullable=False),
        sa.Column("conteudo_sha256", sa.String(64), nullable=False),
        sa.Column("expira_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumida_em", sa.DateTime(timezone=True)),
        sa.Column("revogada_em", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        schema="central_av",
    )
    op.create_index(
        "ix_whatsapp_autorizacoes_conversa_status",
        "whatsapp_autorizacoes",
        ["conversa_id", "consumida_em", "revogada_em"],
        schema="central_av",
    )
    op.execute(
        "GRANT SELECT, INSERT, UPDATE, DELETE ON central_av.whatsapp_autorizacoes "
        "TO ccav_e104_app"
    )


def downgrade() -> None:
    op.execute(
        "REVOKE ALL PRIVILEGES ON central_av.whatsapp_autorizacoes FROM ccav_e104_app"
    )
    op.drop_index("ix_whatsapp_autorizacoes_conversa_status", table_name="whatsapp_autorizacoes", schema="central_av")
    op.drop_table("whatsapp_autorizacoes", schema="central_av")
