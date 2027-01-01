"""Prévia fictícia determinística; não realiza E/S nem envia mensagens."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from itertools import pairwise
from statistics import median

from ..integrations.comercial.contratos import DadosComerciais, Pedido


@dataclass(frozen=True)
class Parametros:
    janela_dias: int = 180
    pedidos_habitual: int = 2
    pedidos_frequencia: int = 3
    dias_inatividade: int = 90
    idade_maxima_dados_horas: int = 24

    def __post_init__(self) -> None:
        if (
            min(
                self.janela_dias,
                self.pedidos_habitual,
                self.dias_inatividade,
                self.idade_maxima_dados_horas,
            )
            < 1
            or self.pedidos_frequencia < 2
        ):
            raise ValueError("parametros invalidos")


@dataclass(frozen=True)
class SinalProduto:
    produto_id: str
    pedidos_distintos: int
    ultima_compra: datetime


@dataclass(frozen=True)
class Decisao:
    produto_id: str
    oferta_id: str
    motivo: str
    preco_atual: Decimal | None = None


@dataclass(frozen=True)
class Previa:
    ficticia: bool
    cliente_id: str
    origem: str
    referencia: datetime
    parametros: Parametros
    estado_historico: str
    ultima_compra: datetime | None
    frequencia_dias: float | None
    possivel_inativo: bool
    habituais: tuple[SinalProduto, ...]
    sugeridos: tuple[Decisao, ...]
    descartados: tuple[Decisao, ...]
    erro_historico: str | None = None


def _atual(data: datetime | None, referencia: datetime, p: Parametros) -> bool:
    return (
        data is not None
        and referencia - timedelta(hours=p.idade_maxima_dados_horas)
        <= data
        <= referencia
    )


def _pedidos(dados: DadosComerciais, referencia: datetime) -> tuple[Pedido, ...]:
    unicos: dict[tuple[str, str, str, str], Pedido] = {}
    for pedido in dados.historico.pedidos:
        chave = (
            pedido.contexto.origem,
            pedido.contexto.empresa,
            pedido.contexto.filial,
            pedido.id,
        )
        itens = {}
        for item in pedido.itens:
            if item.id in itens and itens[item.id] != item:
                raise ValueError("item_duplicado_conflitante")
            if (
                item.quantidade <= 0
                or item.quantidade_devolvida < 0
                or item.quantidade_devolvida > item.quantidade
            ):
                raise ValueError("quantidade_invalida")
            itens[item.id] = item
        normalizado = Pedido(
            pedido.id,
            pedido.cliente_id,
            pedido.contexto,
            pedido.data,
            pedido.atualizado_em,
            pedido.situacao,
            tuple(sorted(itens.values(), key=lambda i: i.id)),
        )
        if chave in unicos and unicos[chave] != normalizado:
            raise ValueError("pedido_duplicado_conflitante")
        unicos[chave] = normalizado
    return tuple(
        sorted(
            (
                p
                for p in unicos.values()
                if p.cliente_id == dados.cliente.id
                and p.contexto.origem == dados.cliente.contexto.origem
                and p.contexto.empresa == dados.cliente.contexto.empresa
                and p.situacao == "EFETIVADO"
                and p.data <= referencia
                and p.atualizado_em <= referencia
                and any(i.quantidade > i.quantidade_devolvida for i in p.itens)
            ),
            key=lambda p: (p.data, p.contexto.filial, p.id),
        )
    )


def gerar_previa(
    dados: DadosComerciais, referencia: datetime, parametros: Parametros = Parametros()
) -> Previa:
    if referencia.utcoffset() is None:
        raise ValueError("referencia deve incluir fuso horario")
    hist = dados.historico
    erro = None
    pedidos: tuple[Pedido, ...] = ()
    disponivel = hist.disponivel and _atual(hist.atualizado_em, referencia, parametros)
    if disponivel:
        try:
            pedidos = _pedidos(dados, referencia)
        except ValueError as exc:
            erro = str(exc)
            disponivel = False
    estado = (
        "INDISPONIVEL"
        if not disponivel
        else (
            "NOVO_CONFIRMADO"
            if not pedidos and hist.cobertura_completa
            else "INSUFICIENTE"
            if len(pedidos) < parametros.pedidos_frequencia
            or not hist.cobertura_completa
            else "DISPONIVEL"
        )
    )
    datas = sorted({p.data.date() for p in pedidos})
    intervalos = [(b - a).days for a, b in pairwise(datas)]
    frequencia = (
        float(median(intervalos))
        if hist.cobertura_completa
        and len(pedidos) >= parametros.pedidos_frequencia
        and intervalos
        else None
    )
    ultima = pedidos[-1].data if pedidos else None
    inativo = bool(
        hist.cobertura_completa
        and ultima
        and referencia - ultima >= timedelta(days=parametros.dias_inatividade)
    )
    equivalencias: dict[str, str] = {}
    for item in dados.equivalencias:
        if item.confiavel:
            if (
                item.produto_origem in equivalencias
                and equivalencias[item.produto_origem] != item.produto_destino
            ):
                raise ValueError("equivalencia_conflitante")
            equivalencias[item.produto_origem] = item.produto_destino
    compras: dict[str, list[datetime]] = {}
    for pedido in pedidos:
        if pedido.data < referencia - timedelta(days=parametros.janela_dias):
            continue
        ids = {
            equivalencias.get(i.produto_id, i.produto_id)
            for i in pedido.itens
            if i.quantidade > i.quantidade_devolvida
        }
        for produto_id in ids:
            compras.setdefault(produto_id, []).append(pedido.data)
    habituais = tuple(
        sorted(
            (
                SinalProduto(k, len(v), max(v))
                for k, v in compras.items()
                if len(v) >= parametros.pedidos_habitual
            ),
            key=lambda x: (
                -x.pedidos_distintos,
                -x.ultima_compra.timestamp(),
                x.produto_id,
            ),
        )
    )
    habitual_ids = {s.produto_id for s in habituais}
    produtos = {p.id: p for p in dados.produtos}
    if len(produtos) != len(dados.produtos):
        raise ValueError("produto_duplicado")
    sugeridos, descartados = [], []
    for oferta in sorted(dados.ofertas, key=lambda o: (o.produto_id, o.id)):
        produto = produtos.get(oferta.produto_id)
        estoques = [
            e
            for e in dados.estoques
            if e.produto_id == oferta.produto_id
            and e.contexto == dados.cliente.contexto
        ]
        precos = [
            x
            for x in dados.precos
            if x.produto_id == oferta.produto_id
            and x.contexto == dados.cliente.contexto
        ]
        motivo = ""
        if (
            not dados.cliente.ativo
            or not dados.cliente.consentimento
            or dados.cliente.bloqueado
            or dados.cliente.retencao_promocional
            or dados.cliente.pendencia_promocional
        ):
            motivo = "cliente_inelegivel"
        elif erro:
            motivo = "historico_inconsistente"
        elif not produto or not produto.ativo:
            motivo = "produto_inexistente_ou_inativo"
        elif oferta.filial != dados.cliente.contexto.filial:
            motivo = "filial_incompativel"
        elif oferta.status != "ATIVA" or not oferta.inicio <= referencia <= oferta.fim:
            motivo = "oferta_inativa_ou_fora_da_vigencia"
        elif (
            len(estoques) != 1
            or not estoques[0].confiavel
            or not _atual(estoques[0].atualizado_em, referencia, parametros)
            or estoques[0].unidade != produto.embalagem
        ):
            motivo = "estoque_desconhecido_ou_nao_confiavel"
        elif estoques[0].disponivel <= 0:
            motivo = "sem_estoque"
        elif (
            len(precos) != 1
            or not precos[0].confiavel
            or not _atual(precos[0].atualizado_em, referencia, parametros)
            or not precos[0].inicio <= referencia <= precos[0].fim
            or precos[0].valor <= 0
            or precos[0].valor != oferta.preco
        ):
            motivo = "preco_desconhecido_invalido_ou_desatualizado"
        elif not disponivel or not hist.cobertura_completa:
            motivo = "historico_indisponivel_ou_cobertura_incompleta"
        elif oferta.produto_id not in habitual_ids and not oferta.geral_aprovada:
            motivo = "sem_habito_ou_oferta_geral_aprovada"
        if motivo:
            descartados.append(Decisao(oferta.produto_id, oferta.id, motivo))
        else:
            sugeridos.append(
                Decisao(
                    oferta.produto_id,
                    oferta.id,
                    "produto_habitual"
                    if oferta.produto_id in habitual_ids
                    else "oferta_geral_aprovada",
                    precos[0].valor,
                )
            )
    return Previa(
        True,
        dados.cliente.id,
        dados.cliente.contexto.origem,
        referencia,
        parametros,
        estado,
        ultima,
        frequencia,
        inativo,
        habituais,
        tuple(sugeridos),
        tuple(descartados),
        erro,
    )
