from sqlalchemy import Engine, create_engine

from ..config import get_settings


def create_db_engine() -> Engine:
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        pool_size=5,
        max_overflow=2,
        pool_recycle=1800,
    )

