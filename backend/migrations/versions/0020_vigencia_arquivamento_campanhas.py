"""Vigência e arquivamento de campanhas sem apagar histórico."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0020_vigencia_arquivamento_campanhas"
down_revision = "0019_campanha_multiplas_imagens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("campanhas", sa.Column("inicio_em", sa.Date(), nullable=True), schema="central_av")
    op.add_column("campanhas", sa.Column("fim_em", sa.Date(), nullable=True), schema="central_av")
    op.add_column("campanhas", sa.Column("excluida_em", sa.DateTime(timezone=True), nullable=True), schema="central_av")
    op.create_check_constraint("ck_campanhas_periodo", "campanhas", "inicio_em IS NULL OR fim_em IS NULL OR fim_em >= inicio_em", schema="central_av")
    op.create_table("campanha_eventos",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("campanha_id", UUID(as_uuid=True), sa.ForeignKey("central_av.campanhas.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("responsavel_id", UUID(as_uuid=True), sa.ForeignKey("central_av.usuarios.id", ondelete="SET NULL")),
        sa.Column("evento", sa.String(40), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        schema="central_av")
    op.execute("GRANT SELECT, INSERT, DELETE ON central_av.campanha_eventos TO central_comercial_av_runtime")


def downgrade() -> None:
    op.drop_table("campanha_eventos", schema="central_av")
    op.drop_constraint("ck_campanhas_periodo", "campanhas", schema="central_av")
    op.drop_column("campanhas", "excluida_em", schema="central_av")
    op.drop_column("campanhas", "fim_em", schema="central_av")
    op.drop_column("campanhas", "inicio_em", schema="central_av")
