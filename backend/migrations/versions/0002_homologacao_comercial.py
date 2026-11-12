"""Adiciona cadastros comerciais e controles de homologação."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002_homologacao_comercial"
down_revision = "0001_nucleo_mvp"
branch_labels = None
depends_on = None
SCHEMA = "central_av"
UUID = postgresql.UUID(as_uuid=True)


def upgrade() -> None:
    op.add_column("clientes", sa.Column("telefone_e164", sa.String(20), nullable=False), schema=SCHEMA)
    op.add_column("clientes", sa.Column("ativo", sa.Boolean, nullable=False, server_default=sa.true()), schema=SCHEMA)
    op.add_column("clientes", sa.Column("homologacao", sa.Boolean, nullable=False, server_default=sa.true()), schema=SCHEMA)
    op.add_column("clientes", sa.Column("autorizado_mensagens_teste", sa.Boolean, nullable=False, server_default=sa.false()), schema=SCHEMA)
    op.add_column("clientes", sa.Column("codigo_externo", sa.String(160)), schema=SCHEMA)
    op.create_unique_constraint("uq_clientes_telefone_e164", "clientes", ["telefone_e164"], schema=SCHEMA)
    op.create_index("ix_clientes_ativo_homologacao", "clientes", ["ativo", "homologacao"], schema=SCHEMA)

    op.create_table("produtos", sa.Column("id", UUID, primary_key=True), sa.Column("codigo", sa.String(80), nullable=False), sa.Column("descricao", sa.String(240), nullable=False), sa.Column("unidade_embalagem", sa.String(80), nullable=False), sa.Column("preco_referencia", sa.Numeric(12, 2), nullable=False), sa.Column("ativo", sa.Boolean, nullable=False, server_default=sa.true()), sa.Column("codigo_externo", sa.String(160)), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.UniqueConstraint("codigo", name="uq_produtos_codigo"), schema=SCHEMA)
    op.create_table("ofertas", sa.Column("id", UUID, primary_key=True), sa.Column("produto_id", UUID, sa.ForeignKey(f"{SCHEMA}.produtos.id", ondelete="RESTRICT"), nullable=False), sa.Column("preco_promocional", sa.Numeric(12, 2), nullable=False), sa.Column("validade_inicio", sa.DateTime(timezone=True)), sa.Column("validade_fim", sa.DateTime(timezone=True)), sa.Column("descricao_comercial", sa.String(500), nullable=False), sa.Column("status", sa.String(32), nullable=False, server_default="ATIVA"), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), schema=SCHEMA)
    op.create_index("ix_ofertas_produto_status", "ofertas", ["produto_id", "status"], schema=SCHEMA)

    op.add_column("campanhas", sa.Column("descricao", sa.String(500)), schema=SCHEMA)
    op.add_column("campanhas", sa.Column("status", sa.String(32), nullable=False, server_default="RASCUNHO"), schema=SCHEMA)
    op.add_column("campanhas", sa.Column("responsavel_id", UUID, sa.ForeignKey(f"{SCHEMA}.usuarios.id", ondelete="SET NULL")), schema=SCHEMA)
    op.create_index("ix_campanhas_status_criacao", "campanhas", ["status", "created_at"], schema=SCHEMA)

    op.create_table("campanha_itens", sa.Column("id", UUID, primary_key=True), sa.Column("campanha_id", UUID, sa.ForeignKey(f"{SCHEMA}.campanhas.id", ondelete="CASCADE"), nullable=False), sa.Column("produto_id", UUID, sa.ForeignKey(f"{SCHEMA}.produtos.id", ondelete="RESTRICT"), nullable=False), sa.Column("oferta_id", UUID, sa.ForeignKey(f"{SCHEMA}.ofertas.id", ondelete="RESTRICT")), sa.Column("codigo_snapshot", sa.String(80), nullable=False), sa.Column("descricao_snapshot", sa.String(240), nullable=False), sa.Column("unidade_snapshot", sa.String(80), nullable=False), sa.Column("preco_referencia_snapshot", sa.Numeric(12, 2), nullable=False), sa.Column("preco_promocional_snapshot", sa.Numeric(12, 2)), sa.Column("texto_snapshot", sa.String(500), nullable=False), sa.Column("validade_inicio_snapshot", sa.DateTime(timezone=True)), sa.Column("validade_fim_snapshot", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()), sa.UniqueConstraint("campanha_id", "produto_id", name="uq_campanha_item_produto"), schema=SCHEMA)
    op.add_column("campanha_destinatarios", sa.Column("permitido_envio_teste", sa.Boolean, nullable=False, server_default=sa.false()), schema=SCHEMA)
    op.add_column("campanha_destinatarios", sa.Column("status_simulacao", sa.String(32), nullable=False, server_default="PENDENTE"), schema=SCHEMA)
    op.add_column("campanha_destinatarios", sa.Column("simulacao_realizada_em", sa.DateTime(timezone=True)), schema=SCHEMA)

    op.add_column("mensagens", sa.Column("modo", sa.String(32), nullable=False, server_default="SIMULADA"), schema=SCHEMA)
    op.add_column("mensagens", sa.Column("status_envio", sa.String(32), nullable=False, server_default="NAO_ENVIADA"), schema=SCHEMA)
    op.add_column("mensagens", sa.Column("campanha_id", UUID, sa.ForeignKey(f"{SCHEMA}.campanhas.id", ondelete="SET NULL")), schema=SCHEMA)
    op.create_index("ix_mensagens_modo_status", "mensagens", ["modo", "status_envio"], schema=SCHEMA)


def downgrade() -> None:
    op.drop_index("ix_mensagens_modo_status", table_name="mensagens", schema=SCHEMA)
    op.drop_column("mensagens", "campanha_id", schema=SCHEMA)
    op.drop_column("mensagens", "status_envio", schema=SCHEMA)
    op.drop_column("mensagens", "modo", schema=SCHEMA)
    op.drop_column("campanha_destinatarios", "simulacao_realizada_em", schema=SCHEMA)
    op.drop_column("campanha_destinatarios", "status_simulacao", schema=SCHEMA)
    op.drop_column("campanha_destinatarios", "permitido_envio_teste", schema=SCHEMA)
    op.drop_table("campanha_itens", schema=SCHEMA)
    op.drop_index("ix_campanhas_status_criacao", table_name="campanhas", schema=SCHEMA)
    op.drop_column("campanhas", "responsavel_id", schema=SCHEMA)
    op.drop_column("campanhas", "status", schema=SCHEMA)
    op.drop_column("campanhas", "descricao", schema=SCHEMA)
    op.drop_index("ix_ofertas_produto_status", table_name="ofertas", schema=SCHEMA)
    op.drop_table("ofertas", schema=SCHEMA)
    op.drop_table("produtos", schema=SCHEMA)
    op.drop_index("ix_clientes_ativo_homologacao", table_name="clientes", schema=SCHEMA)
    op.drop_constraint("uq_clientes_telefone_e164", "clientes", schema=SCHEMA, type_="unique")
    for column in ("codigo_externo", "autorizado_mensagens_teste", "homologacao", "ativo", "telefone_e164"):
        op.drop_column("clientes", column, schema=SCHEMA)
