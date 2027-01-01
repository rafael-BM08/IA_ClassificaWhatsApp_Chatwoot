from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.integrations.forca_vendas import ForcaVendasClient, ForcaVendasError
from app.models import Base, Cliente, Produto, ProdutoEstoque
from app.schemas.catalog import ProdutoAdminRead, ProdutoRead
from app.schemas.conversations import ClienteRead, is_valid_brazilian_e164
from app.services.forca_vendas_sync import synchronize_forca_vendas
from app.services.pendencias_promocionais import campaign_simulation_block_reason


class Source:
    def list_all(self, endpoint: str) -> list[dict[str, object]]:
        return {
            "clientes": [{"CODCLI": 1819, "CLIENTE": "Mercado Teste", "TELENT": "11999990000"}],
            "produtos": [{"CODPROD": 17, "DESCRICAO": "Produto Teste", "DTVENC": "31/12/2027"}],
            "estoque": [
                {"CODFILIAL": 7, "CODPROD": 17, "CUSTOREAL": "12.34", "QTDISPONIVEL": "0"},
                {"CODFILIAL": 8, "CODPROD": 17, "CUSTOREAL": "10.25", "QTDISPONIVEL": "5"},
            ],
        }[endpoint]


@pytest.fixture
def session() -> Session:
    engine = create_engine("sqlite://", execution_options={"schema_translate_map": {"central_av": None}})
    Base.metadata.create_all(engine)
    with Session(engine) as value:
        yield value
    engine.dispose()


def test_sync_is_idempotent_and_preserves_message_authorization(session: Session) -> None:
    result = synchronize_forca_vendas(session, Source())
    session.commit()

    client = session.scalar(select(Cliente).where(Cliente.codigo_externo == "1819"))
    product = session.scalar(select(Produto).where(Produto.codigo_externo == "17"))
    stock = session.scalars(select(ProdutoEstoque)).all()
    assert result["clientes_criados"] == 1
    assert result["produtos_criados"] == 1
    assert client is not None
    assert client.telefone_e164 == "+5511999990000"
    assert client.autorizado_mensagens_teste is False
    assert product is not None
    assert product.preco_referencia is None
    assert product.vencimento == date(2027, 12, 31)
    assert product.unidade_embalagem == "Não informada"
    assert len(stock) == 1
    assert stock[0].filial == "8"
    assert stock[0].custo_real == Decimal("10.2500")

    client.autorizado_mensagens_teste = True
    client.bloqueado = True
    session.commit()
    second_result = synchronize_forca_vendas(session, Source())
    session.commit()
    session.refresh(client)

    assert second_result["clientes_criados"] == 0
    assert second_result["clientes_atualizados"] == 1
    assert client.autorizado_mensagens_teste is True
    assert client.bloqueado is True


def test_sync_skips_clients_without_valid_phone_and_continues(session: Session) -> None:
    class SourceWithInvalidPhones(Source):
        def list_all(self, endpoint: str) -> list[dict[str, object]]:
            if endpoint == "clientes":
                return [
                    {"CODCLI": 1819, "CLIENTE": "Sem telefone", "TELENT": None},
                    {"CODCLI": 1820, "CLIENTE": "Telefone inválido", "TELENT": "123"},
                    {"CODCLI": 1821, "CLIENTE": "DDI inválido", "TELENT": "00000000"},
                    {"CODCLI": 1822, "CLIENTE": "Mercado Teste", "TELENT": "11999990000"},
                ]
            return super().list_all(endpoint)

    result = synchronize_forca_vendas(session, SourceWithInvalidPhones())
    session.commit()

    assert result["clientes_criados"] == 1
    assert result["clientes_sem_telefone_valido"] == 3
    assert session.scalar(select(Cliente).where(Cliente.codigo_externo == "1819")) is None
    assert session.scalar(select(Cliente).where(Cliente.codigo_externo == "1820")) is None
    assert session.scalar(select(Cliente).where(Cliente.codigo_externo == "1821")) is None
    assert session.scalar(select(Cliente).where(Cliente.codigo_externo == "1822")) is not None


def test_legacy_invalid_phone_can_be_read_but_not_used_for_campaigns(session: Session) -> None:
    client = Cliente(nome="Cadastro legado", telefone_e164="+00000000")
    session.add(client)
    session.flush()

    read_model = ClienteRead.model_validate(client)

    assert read_model.telefone_e164 == "+00000000"
    assert not is_valid_brazilian_e164(client.telefone_e164)
    assert "Telefone inválido" in campaign_simulation_block_reason(session, client)


def test_valid_brazilian_e164_requires_assigned_area_code() -> None:
    assert is_valid_brazilian_e164("+5511999990000")
    assert not is_valid_brazilian_e164("+00000000")
    assert not is_valid_brazilian_e164("+5500000000000")


def test_cost_is_excluded_from_operator_product_schema() -> None:
    assert "custos_filiais" not in ProdutoRead.model_fields
    assert "custos_filiais" in ProdutoAdminRead.model_fields


def test_api_payload_supports_common_response_envelopes() -> None:
    assert ForcaVendasClient._records({"data": [{"CODPROD": 17}]}) == [{"CODPROD": 17}]
    with pytest.raises(ForcaVendasError, match="formato_de_resposta_invalido"):
        ForcaVendasClient._records({"erro": "indisponível"})
