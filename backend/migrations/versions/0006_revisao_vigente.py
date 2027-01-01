"""Versiona revisões administrativas e define uma decisão vigente."""

import sqlalchemy as sa
from alembic import op

revision = "0006_revisao_vigente"
down_revision = "0005_troca_senha_obrigatoria"
branch_labels = None
depends_on = None
SCHEMA = "central_av"


def upgrade() -> None:
    op.add_column("classificacao_revisoes", sa.Column("versao", sa.Integer(), nullable=True), schema=SCHEMA)
    op.execute(f"""
        with ranked as (
            select id, row_number() over (partition by classificacao_id order by created_at, id) as versao
            from {SCHEMA}.classificacao_revisoes
        )
        update {SCHEMA}.classificacao_revisoes as revision
        set versao = ranked.versao
        from ranked
        where revision.id = ranked.id
    """)
    op.alter_column("classificacao_revisoes", "versao", nullable=False, schema=SCHEMA)
    op.create_unique_constraint("uq_classificacao_revisoes_versao", "classificacao_revisoes", ["classificacao_id", "versao"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_constraint("uq_classificacao_revisoes_versao", "classificacao_revisoes", schema=SCHEMA, type_="unique")
    op.drop_column("classificacao_revisoes", "versao", schema=SCHEMA)
