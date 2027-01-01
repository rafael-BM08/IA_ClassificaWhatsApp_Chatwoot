"""Campos e auditoria para a integração de consulta Força de Vendas."""

import sqlalchemy as sa
from alembic import op

revision = "0013_integracao_forca_vendas"
down_revision = "0012_recibos_auditoria"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column(
        "produtos",
        "preco_referencia",
        existing_type=sa.Numeric(12, 2),
        nullable=True,
        schema="central_av",
    )
    op.add_column("produtos", sa.Column("vencimento", sa.Date(), nullable=True), schema="central_av")
    op.create_table(
        "produto_estoques",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("produto_id", sa.UUID(), sa.ForeignKey("central_av.produtos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("filial", sa.String(32), nullable=False),
        sa.Column("custo_real", sa.Numeric(14, 4), nullable=False),
        sa.Column("quantidade_disponivel", sa.Numeric(14, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("produto_id", "filial", name="uq_produto_estoque_filial"),
        schema="central_av",
    )
    op.create_index("ix_produto_estoques_filial", "produto_estoques", ["filial"], schema="central_av")
    op.create_table(
        "integracao_sincronizacoes",
        sa.Column("id", sa.UUID(), primary_key=True),
        sa.Column("integracao", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("solicitada_por", sa.UUID(), sa.ForeignKey("central_av.usuarios.id", ondelete="SET NULL")),
        sa.Column("resumo", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        schema="central_av",
    )
    op.execute(
        """
        DO $$
        DECLARE
            application_role text;
        BEGIN
            FOREACH application_role IN ARRAY ARRAY[
                'central_comercial_av_runtime',
                'central_comercial_av_app',
                'ccav_e104_app'
            ] LOOP
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = application_role) THEN
                    EXECUTE format(
                        'GRANT SELECT, INSERT, UPDATE, DELETE ON central_av.produto_estoques TO %I',
                        application_role
                    );
                    EXECUTE format(
                        'GRANT SELECT, INSERT, UPDATE ON central_av.integracao_sincronizacoes TO %I',
                        application_role
                    );
                END IF;
            END LOOP;
        END
        $$
        """
    )


def downgrade() -> None:
    raise RuntimeError("Dados sincronizados e custos importados não podem ser removidos automaticamente")
