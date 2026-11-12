"""Configuração da aplicação sem segredos embutidos no código."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Central Comercial AV"
    environment: str = "development"
    homologation_enabled: bool = True
    admin_token: str | None = None
    ollama_endpoint: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:1.7b-q4_K_M"
    ollama_timeout: float = 20.0
    session_cookie_secure: bool = False
    session_ttl_seconds: int = 28800
    database_url: str = (
        "postgresql+psycopg://central_comercial_av_app@/"
        "central_comercial_av?host=/var/run/postgresql"
    )

    model_config = SettingsConfigDict(
        env_file=None,
        env_prefix="CENTRAL_AV_",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()

