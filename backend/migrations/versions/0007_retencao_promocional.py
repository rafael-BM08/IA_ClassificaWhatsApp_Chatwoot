"""Retém preventivamente clientes com suspeita de descadastramento."""

import sqlalchemy as sa
from alembic import op

revision = "0007_retencao_promocional"
down_revision = "0006_revisao_vigente"
branch_labels = None
depends_on = None
SCHEMA = "central_av"


def upgrade() -> None:
    op.add_column("clientes", sa.Column("retencao_promocional", sa.Boolean(), nullable=False, server_default=sa.false()), schema=SCHEMA)
    op.add_column("clientes", sa.Column("retencao_classificacao_id", sa.UUID(), nullable=True), schema=SCHEMA)
    op.create_foreign_key("fk_clientes_retencao_classificacao", "clientes", "classificacoes_ia", ["retencao_classificacao_id"], ["id"], source_schema=SCHEMA, referent_schema=SCHEMA, ondelete="SET NULL")
    op.alter_column("clientes", "retencao_promocional", server_default=None, schema=SCHEMA)


def downgrade() -> None:
    op.drop_constraint("fk_clientes_retencao_classificacao", "clientes", schema=SCHEMA, type_="foreignkey")
    op.drop_column("clientes", "retencao_classificacao_id", schema=SCHEMA)
    op.drop_column("clientes", "retencao_promocional", schema=SCHEMA)
