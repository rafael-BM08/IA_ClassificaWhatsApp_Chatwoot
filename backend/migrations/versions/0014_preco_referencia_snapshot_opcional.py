"""Allow campaign offers for imported products without reference prices."""

import sqlalchemy as sa
from alembic import op

revision = "0014_snapshot_preco_opcional"
down_revision = "0013_integracao_forca_vendas"
branch_labels = None
depends_on = None

SCHEMA = "central_av"


def upgrade() -> None:
    op.alter_column(
        "campanha_itens",
        "preco_referencia_snapshot",
        existing_type=sa.Numeric(12, 2),
        nullable=True,
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.alter_column(
        "campanha_itens",
        "preco_referencia_snapshot",
        existing_type=sa.Numeric(12, 2),
        nullable=False,
        schema=SCHEMA,
    )
