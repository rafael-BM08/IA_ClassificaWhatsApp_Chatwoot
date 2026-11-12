import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..core.enums import ConversationState


class ClienteCreate(BaseModel):
    nome: str = Field(min_length=1, max_length=160)
    telefone_e164: str = Field(min_length=8, max_length=20)
    identificador_externo: str | None = Field(default=None, max_length=160)
    autorizado_mensagens_teste: bool = False

    @field_validator("nome")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("telefone_e164")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        digits = "".join(character for character in value if character.isdigit())
        digits = digits.removeprefix("00")
        if digits.startswith("55"):
            normalized = f"+{digits}"
        elif len(digits) in {10, 11}:
            normalized = f"+55{digits}"
        else:
            normalized = f"+{digits}"
        if not normalized.startswith("+") or not 8 <= len(normalized[1:]) <= 15:
            raise ValueError("telefone deve usar DDI/DDD brasileiro válido")
        return normalized


class ClienteUpdate(BaseModel):
    nome: str = Field(min_length=1, max_length=160)
    telefone_e164: str = Field(min_length=8, max_length=20)
    autorizado_mensagens_teste: bool = False

    @field_validator("nome")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("telefone_e164")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        return ClienteCreate.normalize_phone(value)


class ClienteRead(ClienteCreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    bloqueado: bool
    ativo: bool
    homologacao: bool
    created_at: datetime
    updated_at: datetime


class ConversaCreate(BaseModel):
    cliente_id: uuid.UUID
    estado: ConversationState = ConversationState.PROMOCAO_ENVIADA


class ConversaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    cliente_id: uuid.UUID
    estado: ConversationState
    vendedor_id: uuid.UUID | None
    created_at: datetime
    updated_at: datetime


class ConversaListRead(ConversaRead):
    cliente_nome: str
    cliente_telefone: str
    ultima_mensagem: str | None = None
    ultima_mensagem_em: datetime | None = None


class MensagemCreate(BaseModel):
    origem_id: str = Field(min_length=1, max_length=240)
    direcao: str = Field(pattern="^(ENTRADA|SAIDA)$")
    conteudo: str = Field(min_length=1)


class MensagemRead(MensagemCreate):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    conversa_id: uuid.UUID
    created_at: datetime
    updated_at: datetime


class ClassificacaoRequest(BaseModel):
    mensagem_id: uuid.UUID


class ClassificacaoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    conversa_id: uuid.UUID
    mensagem_id: uuid.UUID | None
    categoria: str
    requer_revisao: bool
    created_at: datetime


class AdminLogin(BaseModel):
    token: str = Field(min_length=1, max_length=512)

