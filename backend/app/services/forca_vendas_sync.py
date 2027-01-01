"""Sincronização transacional e unidirecional da fonte Força de Vendas."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..integrations.forca_vendas import ForcaVendasClient
from ..models import Cliente, Produto, ProdutoEstoque
from ..schemas.conversations import ClienteCreate, is_valid_brazilian_e164


class ForcaVendasDataError(RuntimeError):
    """Dados remotos incompletos ou conflitantes; nenhuma alteração foi persistida."""


def _required_text(row: dict[str, Any], field: str) -> str:
    value = row.get(field)
    if value is None or not str(value).strip():
        raise ForcaVendasDataError(f"campo_obrigatorio_ausente:{field}")
    return str(value).strip()


def _decimal(value: Any, field: str) -> Decimal:
    try:
        if isinstance(value, str):
            normalized = value.strip()
            if "," in normalized and "." in normalized:
                normalized = normalized.replace(".", "").replace(",", ".")
            else:
                normalized = normalized.replace(",", ".")
            result = Decimal(normalized)
        else:
            result = Decimal(str(value))
        if not result.is_finite():
            raise InvalidOperation
        return result
    except (InvalidOperation, TypeError, ValueError):
        raise ForcaVendasDataError(f"valor_numerico_invalido:{field}") from None


def _date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    try:
        return datetime.fromisoformat(text).date()
    except ValueError:
        pass
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M:%S.%f"):
        try:
            return datetime.strptime(text, pattern).date()
        except ValueError:
            continue
    raise ForcaVendasDataError("data_de_vencimento_invalida")


def _unique_rows(rows: list[dict[str, Any]], key: str) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        code = _required_text(row, key)
        if code in result and result[code] != row:
            raise ForcaVendasDataError(f"codigo_duplicado_conflitante:{key}")
        result[code] = row
    return result


def synchronize_forca_vendas(session: Session, client: ForcaVendasClient) -> dict[str, int]:
    """Busca e valida tudo antes de alterar a base local; nunca escreve na origem."""
    remote_clients = _unique_rows(client.list_all("clientes"), "CODCLI")
    remote_products = _unique_rows(client.list_all("produtos"), "CODPROD")
    remote_stock = client.list_all("estoque")

    parsed_clients: list[tuple[str, str, str]] = []
    skipped_clients = 0
    for code, row in remote_clients.items():
        name = _required_text(row, "CLIENTE")
        phone = row.get("TELENT")
        if phone is None or not str(phone).strip():
            skipped_clients += 1
            continue
        try:
            normalized_phone = ClienteCreate.normalize_phone(str(phone))
        except ValueError:
            skipped_clients += 1
            continue
        if not is_valid_brazilian_e164(normalized_phone):
            skipped_clients += 1
            continue
        parsed_clients.append((code, name, normalized_phone))

    parsed_products: dict[str, tuple[str, date | None]] = {}
    for code, row in remote_products.items():
        parsed_products[code] = (_required_text(row, "DESCRICAO"), _date(row.get("DTVENC")))

    parsed_stock: dict[tuple[str, str], tuple[Decimal, Decimal]] = {}
    for row in remote_stock:
        code = _required_text(row, "CODPROD")
        branch = _required_text(row, "CODFILIAL")
        if code not in parsed_products:
            continue
        cost = _decimal(row.get("CUSTOREAL"), "CUSTOREAL")
        quantity = _decimal(row.get("QTDISPONIVEL"), "QTDISPONIVEL")
        if cost < 0 or quantity < 0:
            raise ForcaVendasDataError("custo_ou_estoque_negativo")
        key = (code, branch)
        value = (cost, quantity)
        if key in parsed_stock and parsed_stock[key] != value:
            raise ForcaVendasDataError("estoque_duplicado_conflitante")
        parsed_stock[key] = value

    local_clients = list(session.scalars(select(Cliente)))
    clients_by_external = {item.codigo_externo: item for item in local_clients if item.codigo_externo}
    clients_by_id = {item.identificador_externo: item for item in local_clients if item.identificador_externo}
    clients_by_phone = {item.telefone_e164: item for item in local_clients}
    created_clients = updated_clients = skipped_conflicts = 0
    for code, name, phone in parsed_clients:
        external_id = f"forca-vendas:{code}"
        existing = clients_by_external.get(code) or clients_by_id.get(external_id)
        phone_owner = clients_by_phone.get(phone)
        if phone_owner is not None and (existing is None or phone_owner.id != existing.id):
            skipped_conflicts += 1
            continue
        if existing is None:
            existing = Cliente(
                nome=name,
                telefone_e164=phone,
                identificador_externo=external_id,
                codigo_externo=code,
                ativo=True,
                homologacao=True,
                autorizado_mensagens_teste=False,
                bloqueado=False,
                retencao_promocional=False,
            )
            session.add(existing)
            created_clients += 1
        else:
            existing.nome = name
            existing.telefone_e164 = phone
            existing.identificador_externo = external_id
            existing.codigo_externo = code
            updated_clients += 1
        clients_by_external[code] = existing
        clients_by_id[external_id] = existing
        clients_by_phone[phone] = existing

    local_products = list(session.scalars(select(Produto)))
    products_by_external = {item.codigo_externo: item for item in local_products if item.codigo_externo}
    products_by_code = {item.codigo: item for item in local_products}
    created_products = updated_products = 0
    for code, (description, expiry) in parsed_products.items():
        product = products_by_external.get(code)
        if product is None:
            possible = products_by_code.get(code)
            if possible is not None and possible.codigo_externo in (None, code):
                product = possible
        if product is None:
            product = Produto(
                codigo=code,
                descricao=description,
                unidade_embalagem="Não informada",
                preco_referencia=None,
                ativo=True,
                codigo_externo=code,
                vencimento=expiry,
            )
            session.add(product)
            created_products += 1
        else:
            product.codigo_externo = code
            product.descricao = description
            product.vencimento = expiry
            updated_products += 1
        products_by_external[code] = product
        products_by_code[code] = product

    session.flush()
    source_product_ids = [products_by_external[code].id for code in parsed_products]
    if source_product_ids:
        session.execute(delete(ProdutoEstoque).where(ProdutoEstoque.produto_id.in_(source_product_ids)))
    stock_rows = 0
    for (code, branch), (cost, quantity) in parsed_stock.items():
        # A Central apresenta o custo somente nas filiais com saldo disponível.
        if quantity <= 0:
            continue
        session.add(
            ProdutoEstoque(
                produto_id=products_by_external[code].id,
                filial=branch,
                custo_real=cost,
                quantidade_disponivel=quantity,
            )
        )
        stock_rows += 1

    return {
        "clientes_criados": created_clients,
        "clientes_atualizados": updated_clients,
        "clientes_sem_telefone_valido": skipped_clients,
        "clientes_com_conflito_telefone": skipped_conflicts,
        "produtos_criados": created_products,
        "produtos_atualizados": updated_products,
        "estoques_filial_com_saldo": stock_rows,
    }
