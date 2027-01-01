import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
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
    email: Mapped[str | None] = mapped_column(String(320), unique=True, nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    nome_usuario: Mapped[str | None] = mapped_column(String(80), unique=True)
    senha_hash: Mapped[str | None] = mapped_column(String(255))
    tipo_usuario: Mapped[str | None] = mapped_column(String(20))
    ultimo_login_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    troca_senha_obrigatoria: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    excluido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), deferred=True)
    excluido_por_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), deferred=True)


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
    retencao_promocional: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    retencao_classificacao_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.classificacoes_ia.id", ondelete="SET NULL"))
    __table_args__ = (Index("ix_clientes_ativo_homologacao", "ativo", "homologacao"),)


class Conversa(Timestamped, Base):
    __tablename__ = "conversas"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cliente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.clientes.id", ondelete="RESTRICT"), nullable=False)
    estado: Mapped[str] = mapped_column(String(32), default=ConversationState.PROMOCAO_ENVIADA.value, nullable=False)
    vendedor_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="SET NULL"))
    arquivada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arquivada_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="RESTRICT"))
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


class WhatsAppEvento(Timestamped, Base):
    __tablename__ = "whatsapp_eventos"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    chave: Mapped[str] = mapped_column(String(240), unique=True, nullable=False)
    externo_id: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    tipo: Mapped[str] = mapped_column(String(32), nullable=False)
    estado: Mapped[str] = mapped_column(String(40), nullable=False)
    ocorrido_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    mensagem_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.mensagens.id", ondelete="RESTRICT"))


class WhatsAppEnvio(Timestamped, Base):
    __tablename__ = "whatsapp_envios"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    chave: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    mensagem_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.mensagens.id", ondelete="RESTRICT"), unique=True, nullable=False)
    externo_id: Mapped[str | None] = mapped_column(String(200), unique=True)
    provedor: Mapped[str] = mapped_column(String(20), nullable=False)
    estado: Mapped[str] = mapped_column(String(40), nullable=False)


class WhatsAppAutorizacao(Timestamped, Base):
    __tablename__ = "whatsapp_autorizacoes"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.conversas.id", ondelete="RESTRICT"), nullable=False)
    vendedor_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="RESTRICT"), nullable=False)
    destinatario_e164: Mapped[str] = mapped_column(String(20), nullable=False)
    conteudo_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    expira_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revogada_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_whatsapp_autorizacoes_conversa_status", "conversa_id", "consumida_em", "revogada_em"),)


class Campanha(Timestamped, Base):
    __tablename__ = "campanhas"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    nome: Mapped[str] = mapped_column(String(160), nullable=False)
    descricao: Mapped[str | None] = mapped_column(String(500))
    inicio_em: Mapped[date | None] = mapped_column(Date)
    fim_em: Mapped[date | None] = mapped_column(Date)
    excluida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mensagem: Mapped[str] = mapped_column(Text, nullable=False)
    imagem_mime: Mapped[str | None] = mapped_column(String(32))
    imagem_dados: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    envio_automatico: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    criacao_origem_id: Mapped[str | None] = mapped_column(String(80))
    status: Mapped[str] = mapped_column(String(32), default=CampaignStatus.RASCUNHO.value, nullable=False)
    responsavel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="SET NULL"))
    ativa: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    __table_args__ = (
        Index("ix_campanhas_status_criacao", "status", "created_at"),
        UniqueConstraint("criacao_origem_id", name="uq_campanhas_criacao_origem"),
    )


class CampanhaImagem(Base):
    __tablename__ = "campanha_imagens"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campanha_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.campanhas.id", ondelete="CASCADE"), nullable=False)
    posicao: Mapped[int] = mapped_column(nullable=False)
    mime: Mapped[str] = mapped_column(String(32), nullable=False)
    dados: Mapped[bytes] = mapped_column(LargeBinary, nullable=False, deferred=True)
    __table_args__ = (UniqueConstraint("campanha_id", "posicao", name="uq_campanha_imagem_posicao"),)


class CampanhaEvento(Base):
    __tablename__ = "campanha_eventos"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    campanha_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.campanhas.id", ondelete="RESTRICT"), nullable=False)
    responsavel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="SET NULL"))
    evento: Mapped[str] = mapped_column(String(40), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class CampanhaAgendamento(Timestamped, Base):
    __tablename__ = "campanha_agendamentos"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    responsavel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="RESTRICT"), nullable=False)
    campanha_1_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.campanhas.id", ondelete="RESTRICT"), nullable=False)
    campanha_2_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.campanhas.id", ondelete="RESTRICT"), nullable=False)
    campanha_3_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.campanhas.id", ondelete="RESTRICT"), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ATIVO")
    proximo_lote_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_campanha_agendamentos_status_proximo", "status", "proximo_lote_em"),)


class CampanhaAgendamentoDestinatario(Timestamped, Base):
    __tablename__ = "campanha_agendamento_destinatarios"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    agendamento_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.campanha_agendamentos.id", ondelete="CASCADE"), nullable=False)
    cliente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.clientes.id", ondelete="RESTRICT"), nullable=False)
    campanha_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.campanhas.id", ondelete="RESTRICT"), nullable=False)
    posicao: Mapped[int] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="PENDENTE")
    motivo: Mapped[str | None] = mapped_column(String(160))
    __table_args__ = (
        UniqueConstraint("agendamento_id", "cliente_id", name="uq_agendamento_cliente"),
        UniqueConstraint("agendamento_id", "posicao", name="uq_agendamento_posicao"),
        Index("ix_agendamento_destinatarios_status_posicao", "agendamento_id", "status", "posicao"),
    )


class Produto(Timestamped, Base):
    __tablename__ = "produtos"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    codigo: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    descricao: Mapped[str] = mapped_column(String(240), nullable=False)
    unidade_embalagem: Mapped[str] = mapped_column(String(80), nullable=False)
    preco_referencia: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
    ativo: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    codigo_externo: Mapped[str | None] = mapped_column(String(160))
    vencimento: Mapped[date | None] = mapped_column(Date)


class ProdutoEstoque(Timestamped, Base):
    __tablename__ = "produto_estoques"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    produto_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.produtos.id", ondelete="CASCADE"), nullable=False)
    filial: Mapped[str] = mapped_column(String(32), nullable=False)
    custo_real: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    quantidade_disponivel: Mapped[float] = mapped_column(Numeric(14, 4), nullable=False)
    __table_args__ = (UniqueConstraint("produto_id", "filial", name="uq_produto_estoque_filial"), Index("ix_produto_estoques_filial", "filial"))


class IntegracaoSincronizacao(Timestamped, Base):
    __tablename__ = "integracao_sincronizacoes"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    integracao: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    solicitada_por: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="SET NULL"))
    resumo: Mapped[str | None] = mapped_column(Text)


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
    preco_referencia_snapshot: Mapped[float | None] = mapped_column(Numeric(12, 2), nullable=True)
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


class ClassificacaoRevisao(Base):
    __tablename__ = "classificacao_revisoes"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    classificacao_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.classificacoes_ia.id", ondelete="RESTRICT"), nullable=False)
    conversa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.conversas.id", ondelete="RESTRICT"), nullable=False)
    categoria_original: Mapped[str] = mapped_column(String(32), nullable=False)
    categoria_corrigida: Mapped[str] = mapped_column(String(32), nullable=False)
    versao: Mapped[int] = mapped_column(nullable=False, default=1)
    justificativa: Mapped[str | None] = mapped_column(Text)
    encaminhar_humano: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    responsavel_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="RESTRICT"), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    __table_args__ = (
        UniqueConstraint("classificacao_id", "versao", name="uq_classificacao_revisoes_versao"),
        Index("ix_classificacao_revisoes_conversa_data", "conversa_id", "created_at"),
    )


class PendenciaPromocional(Timestamped, Base):
    __tablename__ = "pendencias_promocionais"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cliente_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.clientes.id", ondelete="RESTRICT"), nullable=False)
    conversa_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.conversas.id", ondelete="CASCADE"), nullable=False)
    mensagem_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("central_av.mensagens.id", ondelete="CASCADE"), nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="PENDENTE", nullable=False)
    motivo: Mapped[str] = mapped_column(String(120), default="MENSAGEM_RECEBIDA_AGUARDANDO_AVALIACAO", nullable=False)
    resolvida_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    responsavel_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("central_av.usuarios.id", ondelete="SET NULL"))
    justificativa: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("mensagem_id", name="uq_pendencias_promocionais_mensagem"),
        Index("ix_pendencias_promocionais_cliente_status", "cliente_id", "status"),
    )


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

