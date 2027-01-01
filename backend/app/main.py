"""Ponto de entrada mínimo do backend."""

from fastapi import FastAPI

from .api import whatsapp_logging  # noqa: F401
from .api.routes import auth_router, router
from .api.whatsapp import channel_router, webhook_router
from .config import get_settings
from .services.whatsapp_worker import channel_lifespan

settings = get_settings()
app = FastAPI(title=settings.app_name, lifespan=channel_lifespan)
app.include_router(router, prefix="/api")
app.include_router(auth_router, prefix="/auth")
app.include_router(webhook_router)
app.include_router(channel_router)


@app.get("/health", tags=["operacional"])
def health() -> dict[str, str]:
    return {"status": "ok", "environment": settings.environment}

