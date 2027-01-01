"""Auditoria independente de envios e arquivamento de conversas."""

import sqlalchemy as sa
from alembic import op

revision = "0011_auditoria_arquivamento"
down_revision = "0010_autorizacao_envio_unico"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("conversas", sa.Column("arquivada_em", sa.DateTime(timezone=True)), schema="central_av")
    op.add_column("conversas", sa.Column("arquivada_por", sa.UUID(), sa.ForeignKey("central_av.usuarios.id", ondelete="RESTRICT")), schema="central_av")
    op.create_table(
        "whatsapp_auditoria_envios",
        sa.Column("envio_id", sa.UUID(), primary_key=True),
        sa.Column("chave", sa.String(80), nullable=False, unique=True),
        sa.Column("origem_id", sa.String(240), nullable=False, unique=True),
        sa.Column("provedor", sa.String(20), nullable=False),
        sa.Column("externo_id", sa.String(200), unique=True),
        sa.Column("estado", sa.String(40), nullable=False),
        sa.Column("solicitado_em", sa.DateTime(timezone=True), nullable=False),
        sa.Column("atualizado_em", sa.DateTime(timezone=True), nullable=False),
        schema="central_av",
    )
    op.execute("""INSERT INTO central_av.whatsapp_auditoria_envios
        (envio_id, chave, origem_id, provedor, externo_id, estado, solicitado_em, atualizado_em)
        SELECT e.id, e.chave, m.origem_id, e.provedor, e.externo_id, e.estado, e.created_at, e.updated_at
        FROM central_av.whatsapp_envios e JOIN central_av.mensagens m ON m.id=e.mensagem_id""")
    op.execute("GRANT SELECT, INSERT, UPDATE ON central_av.whatsapp_auditoria_envios TO ccav_e104_app")


def downgrade() -> None:
    raise RuntimeError("A auditoria permanente não pode ser removida automaticamente")
