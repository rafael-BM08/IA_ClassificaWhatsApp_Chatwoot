from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal


@dataclass(frozen=True)
class CampaignCompositionItem:
    codigo: str
    descricao: str
    unidade: str
    preco_referencia: Decimal | None
    preco_promocional: Decimal | None
    texto: str
    validade_inicio: datetime | None = None
    validade_fim: datetime | None = None


def format_brl(value: Decimal) -> str:
    formatted = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {formatted}"


def compose_campaign_message(opening: str, items: Iterable[CampaignCompositionItem]) -> str:
    composition = list(items)
    if not composition:
        raise ValueError("campanha precisa de ao menos um item promocional")
    lines = [opening.strip(), "", "Confira os itens selecionados:", ""]
    for item in composition:
        lines.append(f"• {item.codigo} — {item.descricao}")
        lines.append(f"  Embalagem: {item.unidade}")
        if item.preco_promocional is None and item.preco_referencia is None:
            lines.append("  Preço: consulte a oferta")
        elif item.preco_promocional is None:
            lines.append(f"  Preço: {format_brl(item.preco_referencia)}")
        elif item.preco_referencia is None:
            lines.append(f"  Oferta: {format_brl(item.preco_promocional)}")
        else:
            lines.append(f"  De {format_brl(item.preco_referencia)} por {format_brl(item.preco_promocional)}")
        if item.texto and item.texto != item.descricao:
            lines.append(f"  {item.texto}")
        if item.validade_fim:
            lines.append(f"  Validade: até {item.validade_fim.strftime('%d/%m/%Y')}")
        lines.append("")
    lines.append("Simulação de homologação — envio real desabilitado.")
    return "\n".join(lines).strip()


def snapshot_item(item) -> CampaignCompositionItem:
    return CampaignCompositionItem(
        codigo=item.codigo_snapshot,
        descricao=item.descricao_snapshot,
        unidade=item.unidade_snapshot,
        preco_referencia=Decimal(item.preco_referencia_snapshot) if item.preco_referencia_snapshot is not None else None,
        preco_promocional=Decimal(item.preco_promocional_snapshot) if item.preco_promocional_snapshot is not None else None,
        texto=item.texto_snapshot,
        validade_inicio=item.validade_inicio_snapshot,
        validade_fim=item.validade_fim_snapshot,
    )
