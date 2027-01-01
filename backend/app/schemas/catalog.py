import uuid
from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ProdutoCreate(BaseModel):
    codigo: str = Field(min_length=1, max_length=80)
    descricao: str = Field(min_length=1, max_length=240)
    unidade_embalagem: str = Field(min_length=1, max_length=80)
    preco_referencia: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    codigo_externo: str | None = None


class ProdutoRead(ProdutoCreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    ativo: bool
    vencimento: date | None = None
    created_at: datetime
    updated_at: datetime


class ProdutoCustoFilialRead(BaseModel):
    filial: str
    custo_real: Decimal
    quantidade_disponivel: Decimal


class ProdutoAdminRead(ProdutoRead):
    custos_filiais: list[ProdutoCustoFilialRead] = Field(default_factory=list)


class ProdutoCampanhaRead(ProdutoRead):
    estoque_disponivel: Decimal = Field(ge=0)


class ProdutoUpdate(BaseModel):
    codigo: str = Field(min_length=1, max_length=80)
    descricao: str = Field(min_length=1, max_length=240)
    unidade_embalagem: str = Field(min_length=1, max_length=80)
    preco_referencia: Decimal | None = Field(ge=0, decimal_places=2)


class OfertaCreate(BaseModel):
    produto_id: uuid.UUID
    preco_promocional: Decimal = Field(gt=0, decimal_places=2)
    validade_inicio: datetime | None = None
    validade_fim: datetime | None = None
    descricao_comercial: str = Field(min_length=1, max_length=500)


class OfertaMargemCreate(BaseModel):
    produto_id: uuid.UUID
    preco_promocional: Decimal = Field(gt=0, decimal_places=2)


class OfertaMargemRead(BaseModel):
    filial: str
    margem_percentual: Decimal
    minimo_percentual: Decimal
    aprovada: bool
    regra: str


class OfertaRead(OfertaCreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    status: str
    created_at: datetime
    updated_at: datetime
    margens_por_filial: list[OfertaMargemRead] = Field(default_factory=list)


class OfertaUpdate(BaseModel):
    preco_promocional: Decimal = Field(gt=0, decimal_places=2)
    validade_inicio: datetime | None = None
    validade_fim: datetime | None = None
    descricao_comercial: str = Field(min_length=1, max_length=500)


class CampanhaCreate(BaseModel):
    nome: str = Field(min_length=1, max_length=160)
    descricao: str | None = Field(default=None, max_length=500)
    mensagem: str = Field(min_length=1)
    inicio_em: date | None = None
    fim_em: date | None = None


class CampanhaUpdate(BaseModel):
    nome: str = Field(min_length=1, max_length=160)
    descricao: str | None = Field(default=None, max_length=500)
    mensagem: str | None = Field(default=None, min_length=1)
    inicio_em: date | None = None
    fim_em: date | None = None


class CampanhaRead(CampanhaCreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    imagem_mime: str | None = None
    envio_automatico: bool = False
    status: str
    ativa: bool
    created_at: datetime
    updated_at: datetime


class CampanhaListRead(CampanhaRead):
    itens_count: int = 0
    destinatarios_count: int = 0
    destinatarios_simulados: int = 0
    destinatarios_processados: int | None = None


class CampanhaDestinatarioCreate(BaseModel):
    cliente_id: uuid.UUID


class CampanhaItemCreate(BaseModel):
    produto_id: uuid.UUID
    oferta_id: uuid.UUID | None = None


class CampanhaItemRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    campanha_id: uuid.UUID
    produto_id: uuid.UUID
    oferta_id: uuid.UUID | None
    codigo_snapshot: str
    descricao_snapshot: str
    unidade_snapshot: str
    preco_referencia_snapshot: Decimal | None
    preco_promocional_snapshot: Decimal | None
    texto_snapshot: str
    validade_inicio_snapshot: datetime | None = None
    validade_fim_snapshot: datetime | None = None


class CampanhaDestinatarioRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    cliente_id: uuid.UUID
    status_simulacao: str
    simulacao_realizada_em: datetime | None = None
    enviado_em: datetime | None = None
    status_envio: str | None = None


class CampanhaDetalhesRead(BaseModel):
    campanha: CampanhaRead
    itens: list[CampanhaItemRead]
    destinatarios: list[CampanhaDestinatarioRead]


class CampanhaComposicaoItem(BaseModel):
    produto_id: uuid.UUID
    oferta_id: uuid.UUID | None = None


class CampanhaPreviewCreate(BaseModel):
    mensagem_abertura: str = Field(min_length=1, max_length=2000)
    itens: list[CampanhaComposicaoItem] = Field(min_length=1)


class CampanhaComporCreate(BaseModel):
    mensagem_abertura: str = Field(min_length=1, max_length=2000)


class CampanhaPreviewRead(BaseModel):
    mensagem: str

