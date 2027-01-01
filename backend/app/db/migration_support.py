"""Helpers for Alembic schema bootstrap with least-privilege roles."""

from sqlalchemy import text
from sqlalchemy.engine import Connection


def ensure_central_schema(connection: Connection) -> None:
    """Create the application schema only when it is absent."""
    schema_exists = connection.scalar(text("SELECT to_regnamespace('central_av') IS NOT NULL"))
    if schema_exists:
        # End the read transaction so Alembic can start and commit its own migration transaction.
        connection.commit()
        return
    connection.execute(text("CREATE SCHEMA central_av"))
    connection.commit()
