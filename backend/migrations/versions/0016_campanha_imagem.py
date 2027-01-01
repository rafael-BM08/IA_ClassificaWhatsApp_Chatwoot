"""Permite uma oferta em imagem no snapshot da campanha."""

import sqlalchemy as sa
from alembic import op

revision = "0016_campanha_imagem"
down_revision = "0015_exclusao_logica_usuarios"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("campanhas", sa.Column("imagem_mime", sa.String(32)), schema="central_av")
    op.add_column("campanhas", sa.Column("imagem_dados", sa.LargeBinary()), schema="central_av")


def downgrade() -> None:
    op.drop_column("campanhas", "imagem_dados", schema="central_av")
    op.drop_column("campanhas", "imagem_mime", schema="central_av")
