"""Dados canônicos para o protótipo, independentes de banco ou ERP."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol


@dataclass(frozen=True)
class Contexto:
    origem: str
    empresa: str
    filial: str
    regiao: str


@dataclass(frozen=True)
class Cliente:
    id: str
    identificador_externo: str
    contexto: Contexto
    ativo: bool
    consentimento: bool
    bloqueado: bool = False
    retencao_promocional: bool = False
    pendencia_promocional: bool = False


@dataclass(frozen=True)
class Produto:
    id: str
    descricao: str
    embalagem: str
    ativo: bool


@dataclass(frozen=True)
class ItemPedido:
    id: str
    produto_id: str
    quantidade: Decimal
    quantidade_devolvida: Decimal
    unidade: str
    preco_historico: Decimal


@dataclass(frozen=True)
class Pedido:
    id: str
    cliente_id: str
    contexto: Contexto
    data: datetime
    atualizado_em: datetime
    situacao: Literal["EFETIVADO", "CANCELADO", "ABERTO", "DEVOLVIDO"]
    itens: tuple[ItemPedido, ...]


@dataclass(frozen=True)
class Historico:
    disponivel: bool
    cobertura_completa: bool
    atualizado_em: datetime | None
    pedidos: tuple[Pedido, ...]


@dataclass(frozen=True)
class Oferta:
    id: str
    produto_id: str
    filial: str
    preco: Decimal
    status: str
    inicio: datetime
    fim: datetime
    geral_aprovada: bool


@dataclass(frozen=True)
class Estoque:
    produto_id: str
    contexto: Contexto
    disponivel: Decimal
    unidade: str
    atualizado_em: datetime
    confiavel: bool


@dataclass(frozen=True)
class Preco:
    produto_id: str
    contexto: Contexto
    valor: Decimal
    atualizado_em: datetime
    inicio: datetime
    fim: datetime
    confiavel: bool


@dataclass(frozen=True)
class Equivalencia:
    produto_origem: str
    produto_destino: str
    confiavel: bool


@dataclass(frozen=True)
class DadosComerciais:
    cliente: Cliente
    historico: Historico
    produtos: tuple[Produto, ...]
    ofertas: tuple[Oferta, ...]
    estoques: tuple[Estoque, ...]
    precos: tuple[Preco, ...]
    equivalencias: tuple[Equivalencia, ...] = ()


class FonteComercial(Protocol):
    def obter_dados(self, cliente_id: str) -> DadosComerciais: ...
