"""Recibos independentes da mensagem para reconciliação tardia."""

import sqlalchemy as sa
from alembic import op

revision = "0012_recibos_auditoria"
down_revision = "0011_auditoria_arquivamento"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_recibos_auditoria",
        sa.Column("chave", sa.String(64), primary_key=True),
        sa.Column("provedor", sa.String(20), nullable=False),
        sa.Column("externo_id", sa.String(200), nullable=False),
        sa.Column("estado", sa.String(40), nullable=False),
        sa.Column("ocorrido_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("envio_id", sa.UUID(), sa.ForeignKey("central_av.whatsapp_auditoria_envios.envio_id", ondelete="RESTRICT")),
        sa.Column("registrado_em", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        schema="central_av",
    )
    op.execute("GRANT SELECT, INSERT, UPDATE ON central_av.whatsapp_recibos_auditoria TO ccav_e104_app")


def downgrade() -> None:
    raise RuntimeError("Recibos de auditoria não podem ser removidos automaticamente")
