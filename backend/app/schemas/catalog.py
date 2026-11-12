import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class ProdutoCreate(BaseModel):
    codigo: str = Field(min_length=1, max_length=80)
    descricao: str = Field(min_length=1, max_length=240)
    unidade_embalagem: str = Field(min_length=1, max_length=80)
    preco_referencia: Decimal = Field(ge=0, decimal_places=2)
    codigo_externo: str | None = None


class ProdutoRead(ProdutoCreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    ativo: bool
    created_at: datetime
    updated_at: datetime


class ProdutoUpdate(BaseModel):
    codigo: str = Field(min_length=1, max_length=80)
    descricao: str = Field(min_length=1, max_length=240)
    unidade_embalagem: str = Field(min_length=1, max_length=80)
    preco_referencia: Decimal = Field(ge=0, decimal_places=2)


class OfertaCreate(BaseModel):
    produto_id: uuid.UUID
    preco_promocional: Decimal = Field(ge=0, decimal_places=2)
    validade_inicio: datetime | None = None
    validade_fim: datetime | None = None
    descricao_comercial: str = Field(min_length=1, max_length=500)


class OfertaRead(OfertaCreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    status: str
    created_at: datetime
    updated_at: datetime


class OfertaUpdate(BaseModel):
    preco_promocional: Decimal = Field(ge=0, decimal_places=2)
    validade_inicio: datetime | None = None
    validade_fim: datetime | None = None
    descricao_comercial: str = Field(min_length=1, max_length=500)


class CampanhaCreate(BaseModel):
    nome: str = Field(min_length=1, max_length=160)
    descricao: str | None = Field(default=None, max_length=500)
    mensagem: str = Field(min_length=1)


class CampanhaRead(CampanhaCreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    status: str
    ativa: bool
    created_at: datetime
    updated_at: datetime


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
    preco_referencia_snapshot: Decimal
    preco_promocional_snapshot: Decimal | None
    texto_snapshot: str

