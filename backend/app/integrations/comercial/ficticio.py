"""Oito cenários locais e fixos, sem acesso a banco ou rede."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from .contratos import (
    Cliente,
    Contexto,
    DadosComerciais,
    Estoque,
    Historico,
    ItemPedido,
    Oferta,
    Pedido,
    Preco,
    Produto,
)

REFERENCIA = datetime(2026, 11, 23, 12, tzinfo=UTC)


class FonteFicticia:
    def obter_dados(self, cliente_id: str) -> DadosComerciais:
        if cliente_id not in {
            "cerveja",
            "variado",
            "inativo",
            "novo",
            "insuficiente",
            "sem_estoque",
            "bloqueado",
            "regiao",
        }:
            raise KeyError(cliente_id)
        contexto = Contexto("ficticio", "empresa_teste", "filial_1", "regiao_1")
        cliente = Cliente(
            cliente_id,
            f"externo_{cliente_id}",
            contexto,
            True,
            True,
            bloqueado=cliente_id == "bloqueado",
        )
        produtos = (
            Produto("cerveja", "Cerveja ficticia", "CX", True),
            Produto("arroz", "Arroz ficticio", "CX", True),
        )
        quantidade = 0 if cliente_id == "sem_estoque" else 10
        estoques = tuple(
            Estoque(
                p.id,
                contexto,
                Decimal(quantidade if p.id == "cerveja" else 10),
                "CX",
                REFERENCIA,
                True,
            )
            for p in produtos
        )
        precos = tuple(
            Preco(
                p.id,
                contexto,
                Decimal(10),
                REFERENCIA,
                REFERENCIA - timedelta(days=1),
                REFERENCIA + timedelta(days=1),
                True,
            )
            for p in produtos
        )
        ofertas = tuple(
            Oferta(
                f"oferta_{p.id}",
                p.id,
                "filial_1",
                Decimal(10),
                "ATIVA",
                REFERENCIA - timedelta(days=1),
                REFERENCIA + timedelta(days=1),
                p.id == "arroz",
            )
            for p in produtos
        )
        dias = {
            "cerveja": (5, 25, 50),
            "variado": (5, 25, 50),
            "inativo": (100, 120, 150),
            "novo": (),
            "insuficiente": (5,),
            "sem_estoque": (5, 25),
            "bloqueado": (5, 25),
            "regiao": (5, 25),
        }[cliente_id]
        pedidos = []
        for indice, dia in enumerate(dias):
            produto = "arroz" if cliente_id == "variado" and indice == 1 else "cerveja"
            item = ItemPedido(
                f"item_{indice}", produto, Decimal(1), Decimal(0), "CX", Decimal(8)
            )
            pedidos.append(
                Pedido(
                    f"pedido_{indice}",
                    cliente.id,
                    contexto,
                    REFERENCIA - timedelta(days=dia),
                    REFERENCIA,
                    "EFETIVADO",
                    (item,),
                )
            )
        if cliente_id == "regiao":
            precos = tuple(
                replace(p, contexto=replace(contexto, regiao="regiao_2"))
                if p.produto_id == "cerveja"
                else p
                for p in precos
            )
        return DadosComerciais(
            cliente,
            Historico(True, True, REFERENCIA, tuple(pedidos)),
            produtos,
            ofertas,
            estoques,
            precos,
        )
