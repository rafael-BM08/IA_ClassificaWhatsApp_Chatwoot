"""Preserva histórico ao excluir o acesso de usuários."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0015_exclusao_logica_usuarios"
down_revision = "0014_snapshot_preco_opcional"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("usuarios", sa.Column("excluido_em", sa.DateTime(timezone=True), nullable=True), schema="central_av")
    op.add_column("usuarios", sa.Column("excluido_por_id", UUID(as_uuid=True), nullable=True), schema="central_av")


def downgrade() -> None:
    op.drop_column("usuarios", "excluido_por_id", schema="central_av")
    op.drop_column("usuarios", "excluido_em", schema="central_av")
