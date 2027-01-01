"""Exige a troca da senha temporária no primeiro acesso."""

import sqlalchemy as sa
from alembic import op

revision = "0005_troca_senha_obrigatoria"
down_revision = "0004_revisao_classificacoes"
branch_labels = None
depends_on = None
SCHEMA = "central_av"


def upgrade() -> None:
    op.add_column(
        "usuarios",
        sa.Column("troca_senha_obrigatoria", sa.Boolean(), nullable=False, server_default=sa.false()),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_column("usuarios", "troca_senha_obrigatoria", schema=SCHEMA)
