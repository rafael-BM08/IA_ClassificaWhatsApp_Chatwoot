"""A verificação Meta usa segredo na query; omitir access log dessa rota."""

import logging


class WebhookAccessFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return "/webhooks/whatsapp" not in str(record.args)


SuppressWebhookAccess = WebhookAccessFilter


def protect_webhook_logs() -> None:
    logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(item, WebhookAccessFilter) for item in logger.filters):
        logger.addFilter(WebhookAccessFilter())


protect_webhook_logs()
