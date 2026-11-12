import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..core.enums import (
    CampaignStatus,
    ConversationState,
    MessageMode,
    SimulationStatus,
)
from .base import Base


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class Usuario(Timestamped, Base):
    __tablename__ = "usuarios"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Cliente(Timestamped, Base):
    __tablename__ = "clientes"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    telefone_e164: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    identificador_externo: Mapped[str | None] = mapped_column(String(160), unique=True)
    codigo_externo: Mapped[str | None] = mapped_column(String(160))
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    homologacao: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    autorizado_mensagens_teste: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    bloqueado: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    __table_args__ = (Index("ix_clientes_ativo_homologacao", "ativo", "homologacao"),)


class Conversa(Timestamped, Base):
    __tablename__ = "conversas"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cliente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.clientes.id", ondelete="RESTRICT"), nullable=False)
    estado: Mapped[str] = mapped_column(String(32), default=ConversationState.PROMOCAO_ENVIADA.value, nullable=False)
    vendedor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="SET NULL"))
    cliente: Mapped[Cliente] = relationship()
    __table_args__ = (Index("ix_conversas_estado_atualizacao", "estado", "updated_at"),)


class Mensagem(Timestamped, Base):
    __tablename__ = "mensagens"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.conversas.id", ondelete="CASCADE"), nullable=False)
    origem_id: Mapped[str] = mapped_column(String(240), nullable=False)
    direcao: Mapped[str] = mapped_column(String(16), nullable=False)
    conteudo: Mapped[str] = mapped_column(Text, nullable=False)
    modo: Mapped[str] = mapped_column(String(32), default=MessageMode.SIMULADA.value, nullable=False)
    status_envio: Mapped[str] = mapped_column(String(32), default="NAO_ENVIADA", nullable=False)
    campanha_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.campanhas.id", ondelete="SET NULL"))
    __table_args__ = (UniqueConstraint("origem_id", name="uq_mensagens_origem_id"), Index("ix_mensagens_conversa_criacao", "conversa_id", "created_at"))


class Atendimento(Timestamped, Base):
    __tablename__ = "atendimentos"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.conversas.id", ondelete="CASCADE"), nullable=False)
    vendedor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="SET NULL"))
    assumido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finalizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Campanha(Timestamped, Base):
    __tablename__ = "campanhas"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    descricao: Mapped[str | None] = mapped_column(String(500))
    mensagem: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default=CampaignStatus.RASCUNHO.value, nullable=False)
    responsavel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="SET NULL"))
    ativa: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    __table_args__ = (Index("ix_campanhas_status_criacao", "status", "created_at"),)


class Produto(Timestamped, Base):
    __tablename__ = "produtos"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    codigo: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    descricao: Mapped[str] = mapped_column(String(240), nullable=False)
    unidade_embalagem: Mapped[str] = mapped_column(String(80), nullable=False)
    preco_referencia: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    codigo_externo: Mapped[str | None] = mapped_column(String(160))


class Oferta(Timestamped, Base):
    __tablename__ = "ofertas"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    produto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.produtos.id", ondelete="RESTRICT"), nullable=False)
    preco_promocional: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    validade_inicio: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    validade_fim: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    descricao_comercial: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="ATIVA", nullable=False)
    __table_args__ = (Index("ix_ofertas_produto_status", "produto_id", "status"),)


class CampanhaItem(Base):
    __tablename__ = "campanha_itens"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    campanha_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.campanhas.id", ondelete="CASCADE"), nullable=False)
    produto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.produtos.id", ondelete="RESTRICT"), nullable=False)
    oferta_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.ofertas.id", ondelete="RESTRICT"))
    codigo_snapshot: Mapped[str] = mapped_column(String(80), nullable=False)
    descricao_snapshot: Mapped[str] = mapped_column(String(240), nullable=False)
    unidade_snapshot: Mapped[str] = mapped_column(String(80), nullable=False)
    preco_referencia_snapshot: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    preco_promocional_snapshot: Mapped[float | None] = mapped_column(Numeric(12, 2))
    texto_snapshot: Mapped[str] = mapped_column(String(500), nullable=False)
    validade_inicio_snapshot: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    validade_fim_snapshot: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CampanhaDestinatario(Timestamped, Base):
    __tablename__ = "campanha_destinatarios"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campanha_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.campanhas.id", ondelete="CASCADE"), nullable=False)
    cliente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.clientes.id", ondelete="RESTRICT"), nullable=False)
    enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    permitido_envio_teste: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    status_simulacao: Mapped[str] = mapped_column(String(32), default=SimulationStatus.PENDENTE.value, nullable=False)
    simulacao_realizada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (UniqueConstraint("campanha_id", "cliente_id", name="uq_campanha_cliente"),)


class ClassificacaoIA(Timestamped, Base):
    __tablename__ = "classificacoes_ia"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.conversas.id", ondelete="CASCADE"), nullable=False)
    mensagem_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.mensagens.id", ondelete="SET NULL"))
    categoria: Mapped[str] = mapped_column(String(32), nullable=False)
    resposta_bruta: Mapped[str | None] = mapped_column(Text)
    requer_revisao: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class HistoricoEvento(Timestamped, Base):
    __tablename__ = "historico_eventos"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.conversas.id", ondelete="CASCADE"), nullable=False)
    evento: Mapped[str] = mapped_column(String(64), nullable=False)
    origem: Mapped[str] = mapped_column(String(32), nullable=False)
    responsavel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="SET NULL"))
    detalhes: Mapped[str | None] = mapped_column(Text)


class ConsentimentoContato(Timestamped, Base):
    __tablename__ = "consentimentos_contato"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cliente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.clientes.id", ondelete="CASCADE"), nullable=False)
    permitido: Mapped[bool] = mapped_column(Boolean, nullable=False)
    origem: Mapped[str] = mapped_column(String(64), nullable=False)
    __table_args__ = (Index("ix_consentimentos_cliente_data", "cliente_id", "created_at"),)

