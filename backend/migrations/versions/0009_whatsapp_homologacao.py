"""Eventos idempotentes e reserva persistente de envios WhatsApp."""

import sqlalchemy as sa
from alembic import op

revision = "0009_whatsapp_homologacao"
down_revision = "0008_pendencias_promocionais"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for name, columns in [
        (
            "whatsapp_eventos",
            [
                sa.Column("chave", sa.String(240), unique=True, nullable=False),
                sa.Column("externo_id", sa.String(200), nullable=False),
                sa.Column("tipo", sa.String(32), nullable=False),
                sa.Column("estado", sa.String(40), nullable=False),
                sa.Column("ocorrido_em", sa.DateTime(timezone=True), nullable=False),
                sa.Column(
                    "mensagem_id",
                    sa.UUID(),
                    sa.ForeignKey("central_av.mensagens.id", ondelete="RESTRICT"),
                ),
            ],
        ),
        (
            "whatsapp_envios",
            [
                sa.Column("chave", sa.String(80), unique=True, nullable=False),
                sa.Column(
                    "mensagem_id",
                    sa.UUID(),
                    sa.ForeignKey("central_av.mensagens.id", ondelete="RESTRICT"),
                    unique=True,
                    nullable=False,
                ),
                sa.Column("externo_id", sa.String(200), unique=True),
                sa.Column("provedor", sa.String(20), nullable=False),
                sa.Column("estado", sa.String(40), nullable=False),
            ],
        ),
    ]:
        op.create_table(
            name,
            sa.Column("id", sa.UUID(), primary_key=True),
            *columns,
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            schema="central_av",
        )
    op.create_index(
        "ix_whatsapp_eventos_externo_id",
        "whatsapp_eventos",
        ["externo_id"],
        schema="central_av",
    )


def downgrade() -> None:
    op.drop_table("whatsapp_envios", schema="central_av")
    op.drop_table("whatsapp_eventos", schema="central_av")
