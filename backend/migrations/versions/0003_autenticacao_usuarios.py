"""Adiciona credenciais e perfis individuais aos usuários existentes."""

import sqlalchemy as sa
from alembic import op

revision = "0003_autenticacao_usuarios"
down_revision = "0002_homologacao_comercial"
branch_labels = None
depends_on = None
SCHEMA = "central_av"


def upgrade() -> None:
    op.add_column("usuarios", sa.Column("nome_usuario", sa.String(80), nullable=True), schema=SCHEMA)
    op.add_column("usuarios", sa.Column("senha_hash", sa.String(255), nullable=True), schema=SCHEMA)
    op.add_column("usuarios", sa.Column("tipo_usuario", sa.String(20), nullable=True), schema=SCHEMA)
    op.add_column("usuarios", sa.Column("ultimo_login_em", sa.DateTime(timezone=True), nullable=True), schema=SCHEMA)
    op.execute(sa.text(f"CREATE UNIQUE INDEX uq_usuarios_nome_usuario_ci ON {SCHEMA}.usuarios (lower(nome_usuario)) WHERE nome_usuario IS NOT NULL"))
    op.create_check_constraint(
        "ck_usuarios_tipo_usuario",
        "usuarios",
        "tipo_usuario IS NULL OR tipo_usuario IN ('ADMINISTRADOR', 'VENDEDOR')",
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_constraint("ck_usuarios_tipo_usuario", "usuarios", schema=SCHEMA, type_="check")
    op.execute(sa.text(f"DROP INDEX IF EXISTS {SCHEMA}.uq_usuarios_nome_usuario_ci"))
    for column in ("ultimo_login_em", "tipo_usuario", "senha_hash", "nome_usuario"):
        op.drop_column("usuarios", column, schema=SCHEMA)
