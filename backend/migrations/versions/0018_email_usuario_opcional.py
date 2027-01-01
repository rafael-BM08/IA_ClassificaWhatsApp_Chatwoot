"""Torna o email opcional para usuários individuais."""

from alembic import op

revision = "0018_email_usuario_opcional"
down_revision = "0017_envio_imagens_em_lotes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("usuarios", "email", schema="central_av", nullable=True)


def downgrade() -> None:
    op.alter_column("usuarios", "email", schema="central_av", nullable=False)
