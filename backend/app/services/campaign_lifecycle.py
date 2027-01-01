"""Regras de vigência e histórico das campanhas."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from ..models import Campanha

BUSINESS_TZ = ZoneInfo("America/Sao_Paulo")


def local_today(now: datetime | None = None) -> date:
    return (now or datetime.now(BUSINESS_TZ)).astimezone(BUSINESS_TZ).date()


def campaign_block_reason(campaign: Campanha, today: date | None = None) -> str | None:
    day = today or local_today()
    if getattr(campaign, "excluida_em", None) is not None:
        return "Campanha arquivada"
    start = getattr(campaign, "inicio_em", None)
    end = getattr(campaign, "fim_em", None)
    if start is not None and day < start:
        return "Campanha ainda não iniciou"
    if end is not None and day > end:
        return "Campanha expirada"
    return None


def validate_window(start: date | None, end: date | None) -> None:
    if start is not None and end is not None and end < start:
        raise ValueError("data final anterior à inicial")
