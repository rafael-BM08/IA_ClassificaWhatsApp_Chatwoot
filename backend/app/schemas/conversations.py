import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ..core.enums import ConversationState

_BRAZIL_DDDS = frozenset(
    {
        11, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 24, 27, 28,
        31, 32, 33, 34, 35, 37, 38, 41, 42, 43, 44, 45, 46, 47, 48, 49,
        51, 53, 54, 55, 61, 62, 63, 64, 65, 66, 67, 68, 69, 71, 73, 74,
        75, 77, 79, 81, 82, 83, 84, 85, 86, 87, 88, 89, 91, 92, 93, 94,
        95, 96, 97, 98, 99,
    }
)


def is_valid_brazilian_e164(value: str) -> bool:
    """Check the E.164 shape and an assigned Brazilian area code."""
    if not value.startswith("+55") or not value[1:].isdigit():
        return False
    national = value[3:]
    return len(national) in {10, 11} and int(national[:2]) in _BRAZIL_DDDS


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


class ClienteRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    nome: str
    telefone_e164: str
    identificador_externo: str | None = None
    autorizado_mensagens_teste: bool
    bloqueado: bool
    retencao_promocional: bool
    ativo: bool
    homologacao: bool
    elegivel_para_simulacao: bool = False
    motivo_bloqueio_simulacao: str | None = None
    created_at: datetime
    updated_at: datetime
    codigo_externo: str | None = None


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
    vendedor_nome: str | None = None


class ContextoProdutoRead(BaseModel):
    codigo: str
    descricao: str
    unidade: str
    preco_referencia: Decimal | None
    preco_promocional: Decimal | None = None
    texto_oferta: str
    validade_inicio: datetime | None = None
    validade_fim: datetime | None = None


class ContextoCampanhaRead(BaseModel):
    id: uuid.UUID
    nome: str
    status: str
    created_at: datetime


class ContextoComercialRead(BaseModel):
    campanha: ContextoCampanhaRead | None = None
    produtos: list[ContextoProdutoRead] = Field(default_factory=list)


class MensagemCreate(BaseModel):
    origem_id: str = Field(min_length=1, max_length=240)
    direcao: str = Field(pattern="^(ENTRADA|SAIDA)$")
    conteudo: str = Field(min_length=1)


class MensagemRead(MensagemCreate):
    model_config = ConfigDict(from_attributes=True)
    autor_nome: str | None = None
    id: uuid.UUID
    conversa_id: uuid.UUID
    campanha_id: uuid.UUID | None = None
    created_at: datetime
    modo: str
    status_envio: str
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


class ClassificacaoRevisaoCreate(BaseModel):
    categoria_corrigida: str = Field(pattern="^(INTERESSADO|SEM_INTERESSE|SOLICITOU_HUMANO|NAO_CONTATAR|INDEFINIDO)$")
    versao_base: int = Field(default=0, ge=0)
    justificativa: str | None = Field(default=None, max_length=1000)
    encaminhar_humano: bool = False


class ClassificacaoRevisaoRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    classificacao_id: uuid.UUID
    conversa_id: uuid.UUID
    categoria_original: str
    categoria_corrigida: str
    versao: int
    justificativa: str | None
    encaminhar_humano: bool
    responsavel_id: uuid.UUID
    created_at: datetime


class ClassificacaoPendenteRead(ClassificacaoRead):
    mensagem: str | None = None


class PendenciaPromocionalRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    cliente_id: uuid.UUID
    conversa_id: uuid.UUID
    mensagem_id: uuid.UUID
    status: str
    motivo: str
    created_at: datetime
    resolvida_em: datetime | None
    responsavel_id: uuid.UUID | None
    justificativa: str | None
    cliente_nome: str
    mensagem: str
    classificacao_id: uuid.UUID | None = None
    categoria_sugerida: str | None = None
    conversa_estado: str
    updated_at: datetime


class PendenciaResolucaoCreate(BaseModel):
    decisao: str = Field(pattern="^(CONFIRMAR_NAO_CONTATO|RESOLVER|MANTER_PENDENTE)$")
    justificativa: str = Field(min_length=3, max_length=2000, pattern=r"\S")
    versao_base: datetime


class ManualHumanForwardCreate(BaseModel):
    motivo: str = Field(min_length=1, max_length=1000)


class WhatsAppAuthorizationCreate(BaseModel):
    conversa_id: uuid.UUID
    vendedor_id: uuid.UUID
    destinatario_e164: str = Field(min_length=8, max_length=20)
    conteudo: str = Field(min_length=1, max_length=4096)
    validade_segundos: int = Field(default=300, ge=30, le=600)


class WhatsAppAuthorizationRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    conversa_id: uuid.UUID
    vendedor_id: uuid.UUID
    destinatario_mascarado: str
    conteudo_sha256: str
    expira_em: datetime
    consumida_em: datetime | None
    revogada_em: datetime | None


class AdminLogin(BaseModel):
    username: str | None = Field(default=None, min_length=1, max_length=80)
    password: str | None = Field(default=None, min_length=1, max_length=256)
    token: str | None = Field(default=None, min_length=1, max_length=512)


class PasswordChange(BaseModel):
    senha_atual: str = Field(min_length=1, max_length=256)
    nova_senha: str = Field(min_length=8, max_length=256)


class UsuarioCreate(BaseModel):
    nome: str = Field(min_length=1, max_length=160)
    email: str | None = Field(default=None, min_length=3, max_length=320)
    nome_usuario: str = Field(pattern=r"^[A-Za-z0-9._-]{3,80}$")
    password: str = Field(min_length=8, max_length=256)
    tipo_usuario: str = Field(pattern=r"^(ADMINISTRADOR|VENDEDOR)$")


class UsuarioRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    nome: str
    email: str | None
    nome_usuario: str | None
    tipo_usuario: str | None
    ativo: bool
    created_at: datetime
    ultimo_login_em: datetime | None


class UsuarioStatusUpdate(BaseModel):
    ativo: bool

