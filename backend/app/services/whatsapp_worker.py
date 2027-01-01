import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from ..config import get_settings
from ..db.session import SessionLocal
from .pendencias_promocionais import reconcile_existing_classification_pendings
from .whatsapp import classify_next

logger = logging.getLogger(__name__)


async def worker() -> None:
    try:
        with SessionLocal() as session:
            reconciled = reconcile_existing_classification_pendings(session)
            session.commit()
        if reconciled:
            logger.info(
                "WhatsApp: pendências antigas de mensagens de continuidade resolvidas=%d",
                reconciled,
            )
    except Exception:  # noqa: BLE001 - sem detalhes pessoais em logs
        logger.warning("WhatsApp: reconciliação de pendências promocionais pendente")

    while True:
        try:
            with SessionLocal() as session:
                processed = await classify_next(session, get_settings())
            if not processed:
                await asyncio.sleep(2)
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - supervisor mantém o trabalho durável, sem expor exceções com dados pessoais
            # Não registrar payload, prompt, URL de conexão, credenciais ou remetentes.
            logger.warning(
                "WhatsApp: processamento pendente; verificar configuração/infraestrutura"
            )
            await asyncio.sleep(5)


@asynccontextmanager
async def channel_lifespan(app):
    settings = get_settings()
    worker_allowed = settings.whatsapp_enabled and (
        settings.whatsapp_provider == "SIMULADO"
        or (
            settings.whatsapp_live_authorized
            and settings.whatsapp_external_backup_verified
        )
    )
    task = asyncio.create_task(worker()) if worker_allowed else None
    campaign_task = None
    if worker_allowed and settings.whatsapp_campaign_send_enabled and settings.whatsapp_provider == "WHATSAPP_WEB":
        from .campaign_schedule_worker import worker as campaign_schedule_worker

        campaign_task = asyncio.create_task(campaign_schedule_worker())
    bridge_task = None
    direct_chatwoot_ready = bool(settings.chatwoot_public_url and settings.chatwoot_inbox_identifier)
    if settings.chatwoot_bridge_enabled and (direct_chatwoot_ready or settings.chatwoot_bridge_token):
        from .chatwoot_bridge import worker as chatwoot_bridge_worker

        bridge_task = asyncio.create_task(chatwoot_bridge_worker())
    try:
        yield
    finally:
        for background_task in (task, bridge_task, campaign_task):
            if background_task:
                background_task.cancel()
                with suppress(asyncio.CancelledError):
                    await background_task
