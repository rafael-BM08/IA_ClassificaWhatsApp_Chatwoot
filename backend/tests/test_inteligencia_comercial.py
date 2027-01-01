from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest

from app.integrations.comercial.contratos import Equivalencia
from app.integrations.comercial.ficticio import REFERENCIA, FonteFicticia
from app.services.inteligencia_comercial import Parametros, gerar_previa


def dados(nome="cerveja"):
    return FonteFicticia().obter_dados(nome)


def motivos(preview):
    return {d.produto_id: d.motivo for d in preview.descartados}


def test_habituais_frequencia_recencia_e_parametros():
    resultado = gerar_previa(dados(), REFERENCIA)
    assert resultado.habituais[0].produto_id == "cerveja"
    assert resultado.habituais[0].pedidos_distintos == 3
    assert resultado.ultima_compra == REFERENCIA - timedelta(days=5)
    assert resultado.frequencia_dias == 22.5
    assert (
        gerar_previa(dados(), REFERENCIA, Parametros(pedidos_habitual=4)).habituais
        == ()
    )
    assert resultado.ficticia and resultado.origem == "ficticio"


@pytest.mark.parametrize(
    ("nome", "estado", "inativo"),
    [
        ("novo", "NOVO_CONFIRMADO", False),
        ("insuficiente", "INSUFICIENTE", False),
        ("inativo", "DISPONIVEL", True),
    ],
)
def test_estado_cliente(nome, estado, inativo):
    resultado = gerar_previa(dados(nome), REFERENCIA)
    assert resultado.estado_historico == estado
    assert resultado.possivel_inativo == inativo


def test_historico_indisponivel_nao_significa_cliente_novo():
    base = dados("novo")
    resultado = gerar_previa(
        replace(base, historico=replace(base.historico, disponivel=False)), REFERENCIA
    )
    assert resultado.estado_historico == "INDISPONIVEL"
    assert not resultado.sugeridos


def test_cancelamento_devolucao_e_parcial():
    base = dados()
    primeiro, segundo, terceiro = base.historico.pedidos
    item = segundo.itens[0]
    pedidos = (
        replace(primeiro, situacao="CANCELADO"),
        replace(segundo, itens=(replace(item, quantidade_devolvida=item.quantidade),)),
        terceiro,
    )
    resultado = gerar_previa(
        replace(base, historico=replace(base.historico, pedidos=pedidos)), REFERENCIA
    )
    assert not resultado.habituais
    parcial = replace(item, quantidade=Decimal(2), quantidade_devolvida=Decimal(1))
    resultado = gerar_previa(
        replace(
            base,
            historico=replace(
                base.historico, pedidos=(replace(segundo, itens=(parcial,)), terceiro)
            ),
        ),
        REFERENCIA,
    )
    assert resultado.habituais[0].pedidos_distintos == 2


def test_deduplicacao_pedidos_itens_e_conflito():
    base = dados("insuficiente")
    pedido = base.historico.pedidos[0]
    duplicado = replace(pedido, itens=pedido.itens * 2)
    resultado = gerar_previa(
        replace(base, historico=replace(base.historico, pedidos=(pedido, duplicado))),
        REFERENCIA,
    )
    assert not resultado.habituais
    conflito = replace(pedido, situacao="CANCELADO")
    resultado = gerar_previa(
        replace(base, historico=replace(base.historico, pedidos=(pedido, conflito))),
        REFERENCIA,
    )
    assert resultado.erro_historico == "pedido_duplicado_conflitante"
    assert not resultado.sugeridos


def test_equivalencia_confiavel():
    base = dados()
    pedidos = tuple(
        replace(p, itens=(replace(p.itens[0], produto_id="cerveja_antiga"),))
        for p in base.historico.pedidos
    )
    base = replace(
        base,
        historico=replace(base.historico, pedidos=pedidos),
        equivalencias=(Equivalencia("cerveja_antiga", "cerveja", True),),
    )
    assert gerar_previa(base, REFERENCIA).habituais[0].produto_id == "cerveja"
    base = replace(
        base, equivalencias=(Equivalencia("cerveja_antiga", "cerveja", False),)
    )
    assert gerar_previa(base, REFERENCIA).habituais[0].produto_id == "cerveja_antiga"


def test_bloqueio_estoque_e_regiao():
    assert (
        motivos(gerar_previa(dados("sem_estoque"), REFERENCIA))["cerveja"]
        == "sem_estoque"
    )
    assert not gerar_previa(dados("bloqueado"), REFERENCIA).sugeridos
    assert (
        motivos(gerar_previa(dados("regiao"), REFERENCIA))["cerveja"]
        == "preco_desconhecido_invalido_ou_desatualizado"
    )
    base = dados()
    assert not gerar_previa(
        replace(base, cliente=replace(base.cliente, consentimento=False)), REFERENCIA
    ).sugeridos


def test_oferta_filial_vigencia_e_preco():
    base = dados()
    oferta = base.ofertas[0]
    assert (
        motivos(
            gerar_previa(
                replace(base, ofertas=(replace(oferta, filial="outra"),)), REFERENCIA
            )
        )["cerveja"]
        == "filial_incompativel"
    )
    assert (
        motivos(
            gerar_previa(
                replace(
                    base,
                    ofertas=(replace(oferta, fim=REFERENCIA - timedelta(seconds=1)),),
                ),
                REFERENCIA,
            )
        )["cerveja"]
        == "oferta_inativa_ou_fora_da_vigencia"
    )
    for preco in (
        replace(base.precos[0], valor=Decimal(0)),
        replace(base.precos[0], atualizado_em=REFERENCIA - timedelta(days=2)),
        replace(base.precos[0], valor=Decimal(11)),
    ):
        resultado = gerar_previa(
            replace(base, precos=(preco, base.precos[1])), REFERENCIA
        )
        assert (
            motivos(resultado)["cerveja"]
            == "preco_desconhecido_invalido_ou_desatualizado"
        )


def test_resultado_deterministico_oito_cenarios():
    fonte = FonteFicticia()
    for nome in (
        "cerveja",
        "variado",
        "inativo",
        "novo",
        "insuficiente",
        "sem_estoque",
        "bloqueado",
        "regiao",
    ):
        base = fonte.obter_dados(nome)
        assert gerar_previa(base, REFERENCIA) == gerar_previa(base, REFERENCIA)
        assert gerar_previa(base, REFERENCIA).referencia == REFERENCIA
        assert len(gerar_previa(base, REFERENCIA).sugeridos) + len(
            gerar_previa(base, REFERENCIA).descartados
        ) == len(base.ofertas)


def test_estoque_desatualizado_unidade_e_oferta_sem_produto():
    base = dados()
    for estoque in (
        replace(base.estoques[0], atualizado_em=REFERENCIA - timedelta(days=2)),
        replace(base.estoques[0], unidade="UN"),
        replace(base.estoques[0], confiavel=False),
    ):
        resultado = gerar_previa(
            replace(base, estoques=(estoque, base.estoques[1])), REFERENCIA
        )
        assert motivos(resultado)["cerveja"] == "estoque_desconhecido_ou_nao_confiavel"
    oferta = replace(base.ofertas[0], produto_id="inexistente")
    assert (
        motivos(gerar_previa(replace(base, ofertas=(oferta,)), REFERENCIA))[
            "inexistente"
        ]
        == "produto_inexistente_ou_inativo"
    )


def test_item_com_mesma_chave_e_valores_diferentes_bloqueia():
    base = dados()
    pedido = base.historico.pedidos[0]
    item = pedido.itens[0]
    pedido = replace(pedido, itens=(item, replace(item, quantidade=Decimal(2))))
    resultado = gerar_previa(
        replace(base, historico=replace(base.historico, pedidos=(pedido,))), REFERENCIA
    )
    assert resultado.erro_historico == "item_duplicado_conflitante"
    assert not resultado.sugeridos
