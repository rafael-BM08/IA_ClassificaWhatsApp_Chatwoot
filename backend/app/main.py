"""Ponto de entrada mínimo do backend."""

from fastapi import FastAPI

from .api.routes import auth_router, router
from .config import get_settings

settings = get_settings()
app = FastAPI(title=settings.app_name)
app.include_router(router, prefix="/api")
app.include_router(auth_router, prefix="/auth")


@app.get("/health", tags=["operacional"])
def health() -> dict[str, str]:
    return {"status": "ok", "environment": settings.environment}

