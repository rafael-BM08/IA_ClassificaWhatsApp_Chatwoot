from pydantic import BaseModel, Field


class HomologationCleanupRequest(BaseModel):
    confirmation: str = Field(min_length=1)
    password: str = Field(min_length=1)


class HomologationCleanupPreview(BaseModel):
    environment: str
    tables_to_clear: list[str]
    tables_preserved: list[str]
    unknown_tables: list[str]
    counts: dict[str, int]
    blocked: bool
    blocked_reason: str | None = None


class HomologationCleanupResult(BaseModel):
    deleted: dict[str, int]
    preserved: dict[str, int]
    administrator_id: str
