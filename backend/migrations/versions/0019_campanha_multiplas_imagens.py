"""Fotos adicionais em ordem para campanhas manuais de imagem."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0019_campanha_multiplas_imagens"
down_revision = "0018_email_usuario_opcional"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "campanha_imagens",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("campanha_id", UUID(as_uuid=True), sa.ForeignKey("central_av.campanhas.id", ondelete="CASCADE"), nullable=False),
        sa.Column("posicao", sa.Integer(), nullable=False),
        sa.Column("mime", sa.String(32), nullable=False),
        sa.Column("dados", sa.LargeBinary(), nullable=False),
        sa.UniqueConstraint("campanha_id", "posicao", name="uq_campanha_imagem_posicao"),
        schema="central_av",
    )
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON central_av.campanha_imagens TO central_comercial_av_runtime")


def downgrade() -> None:
    op.drop_table("campanha_imagens", schema="central_av")
