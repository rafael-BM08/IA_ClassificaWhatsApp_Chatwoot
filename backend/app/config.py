"""Configuração da aplicação sem segredos embutidos no código."""

from functools import lru_cache
from uuid import UUID

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Central Comercial AV"
    environment: str = "development"
    homologation_enabled: bool = True
    whatsapp_provider: str = "SIMULADO"
    whatsapp_enabled: bool = False
    whatsapp_external_send_enabled: bool = False
    whatsapp_live_authorized: bool = False
    whatsapp_external_backup_verified: bool = False
    whatsapp_app_id: str | None = None
    whatsapp_waba_id: str | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_graph_version: str | None = None
    whatsapp_access_token: str | None = Field(default=None,repr=False)
    whatsapp_app_secret: str | None = Field(default=None,repr=False)
    whatsapp_verify_token: str | None = Field(default=None,repr=False)
    whatsapp_allowed_numbers: list[str] = []
    whatsapp_first_contact_message: UUID | None = None
    whatsapp_current_db_test_send_enabled: bool = False
    whatsapp_campaign_send_enabled: bool = False
    whatsapp_web_enabled: bool = False
    whatsapp_web_control_url: str = "http://127.0.0.1:8025"
    whatsapp_web_control_token: str | None = Field(default=None, repr=False)
    whatsapp_web_event_secret: str | None = Field(default=None, repr=False)
    whatsapp_web_session_directory: str = "C:/ProgramData/CentralComercialAV/whatsapp-web-session"
    chatwoot_bridge_enabled: bool = False
    chatwoot_bridge_url: str = "http://127.0.0.1:3005"
    chatwoot_bridge_token: str | None = Field(default=None, repr=False)
    chatwoot_public_url: str | None = None
    chatwoot_inbox_identifier: str | None = None
    chatwoot_api_token: str | None = Field(default=None, repr=False)
    chatwoot_account_id: str | None = None
    chatwoot_routing_team_id: str | None = None
    chatwoot_sync_database: str = "logs/chatwoot-sync.sqlite3"
    forca_vendas_api_url: str = "http://localhost:8503"
    forca_vendas_api_token: SecretStr | None = Field(default=None, repr=False)
    forca_vendas_page_size: int = Field(default=1000, ge=1, le=1000)
    admin_token: str | None = Field(default=None,repr=False)
    ollama_endpoint: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3:1.7b-q4_K_M"
    ollama_timeout: float = 20.0
    session_cookie_secure: bool = False
    session_ttl_seconds: int = 28800
    homologation_cleanup_enabled: bool = False
    homologation_backup_directory: str = "/var/lib/central-comercial-av/backups"
    homologation_backup_timeout_seconds: int = 300
    database_name: str = "central_comercial_av"
    database_url: str = Field(default=(
        "postgresql+psycopg://central_comercial_av_app@/"
        "central_comercial_av?host=/var/run/postgresql"
    ),repr=False)

    model_config = SettingsConfigDict(
        env_file=None,
        env_prefix="CENTRAL_AV_",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()

