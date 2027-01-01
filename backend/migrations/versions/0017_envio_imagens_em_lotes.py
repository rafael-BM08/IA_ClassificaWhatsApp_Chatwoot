"""Fila persistente para três imagens alternadas em lotes de três contatos."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import UUID

revision = "0017_envio_imagens_em_lotes"
down_revision = "0016_campanha_imagem"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("campanhas", sa.Column("envio_automatico", sa.Boolean(), nullable=False, server_default=sa.false()), schema="central_av")
    op.add_column("campanhas", sa.Column("criacao_origem_id", sa.String(80)), schema="central_av")
    op.create_unique_constraint("uq_campanhas_criacao_origem", "campanhas", ["criacao_origem_id"], schema="central_av")
    op.create_table(
        "campanha_agendamentos",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("responsavel_id", UUID(as_uuid=True), sa.ForeignKey("central_av.usuarios.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("campanha_1_id", UUID(as_uuid=True), sa.ForeignKey("central_av.campanhas.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("campanha_2_id", UUID(as_uuid=True), sa.ForeignKey("central_av.campanhas.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("campanha_3_id", UUID(as_uuid=True), sa.ForeignKey("central_av.campanhas.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("proximo_lote_em", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        schema="central_av",
    )
    op.create_index("ix_campanha_agendamentos_status_proximo", "campanha_agendamentos", ["status", "proximo_lote_em"], schema="central_av")
    op.create_table(
        "campanha_agendamento_destinatarios",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("agendamento_id", UUID(as_uuid=True), sa.ForeignKey("central_av.campanha_agendamentos.id", ondelete="CASCADE"), nullable=False),
        sa.Column("cliente_id", UUID(as_uuid=True), sa.ForeignKey("central_av.clientes.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("campanha_id", UUID(as_uuid=True), sa.ForeignKey("central_av.campanhas.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("posicao", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("motivo", sa.String(160)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("agendamento_id", "cliente_id", name="uq_agendamento_cliente"),
        sa.UniqueConstraint("agendamento_id", "posicao", name="uq_agendamento_posicao"),
        schema="central_av",
    )
    op.create_index("ix_agendamento_destinatarios_status_posicao", "campanha_agendamento_destinatarios", ["agendamento_id", "status", "posicao"], schema="central_av")
    op.execute("""
        DO $$
        DECLARE application_role text;
        BEGIN
            FOREACH application_role IN ARRAY ARRAY[
                'central_comercial_av_runtime', 'central_comercial_av_app', 'ccav_e104_app'
            ] LOOP
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = application_role) THEN
                    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON central_av.campanha_agendamentos TO %I', application_role);
                    EXECUTE format('GRANT SELECT, INSERT, UPDATE, DELETE ON central_av.campanha_agendamento_destinatarios TO %I', application_role);
                END IF;
            END LOOP;
        END
        $$
    """)


def downgrade() -> None:
    op.drop_index("ix_agendamento_destinatarios_status_posicao", table_name="campanha_agendamento_destinatarios", schema="central_av")
    op.drop_table("campanha_agendamento_destinatarios", schema="central_av")
    op.drop_index("ix_campanha_agendamentos_status_proximo", table_name="campanha_agendamentos", schema="central_av")
    op.drop_table("campanha_agendamentos", schema="central_av")
    op.drop_constraint("uq_campanhas_criacao_origem", "campanhas", schema="central_av")
    op.drop_column("campanhas", "criacao_origem_id", schema="central_av")
    op.drop_column("campanhas", "envio_automatico", schema="central_av")
