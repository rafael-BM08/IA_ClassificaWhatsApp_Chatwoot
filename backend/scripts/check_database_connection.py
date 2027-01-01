"""Confere o banco configurado antes de iniciar a Central local."""

import sys
import socket
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import get_settings  # noqa: E402


def main() -> int:
    url = make_url(get_settings().database_url)
    print(f"Banco configurado: {url.host}:{url.port}/{url.database} (usuario: {url.username})")
    try:
        with socket.create_connection((url.host, url.port), timeout=3):
            pass
    except OSError as exc:
        code = getattr(exc, "winerror", None) or getattr(exc, "errno", None)
        print(
            f"PostgreSQL nao aceita conexao TCP em {url.host}:{url.port} "
            f"({type(exc).__name__}, codigo {code}). Verifique se o servico correto esta iniciado.",
            file=sys.stderr,
        )
        return 1
    try:
        engine = create_engine(url, connect_args={"connect_timeout": 5})
        with engine.connect() as connection:
            database, address, port, username = connection.execute(
                text("SELECT current_database(), inet_server_addr(), inet_server_port(), current_user")
            ).one()
            try:
                revision = connection.execute(text("SELECT version_num FROM central_av.alembic_version")).scalar_one()
            except SQLAlchemyError:
                revision = "indisponivel para o usuario de aplicacao"
        engine.dispose()
    except SQLAlchemyError as exc:
        state = getattr(getattr(exc, "orig", None), "sqlstate", None)
        print(f"Conexao TCP aceita, mas a consulta PostgreSQL falhou (SQLSTATE: {state or 'indisponivel'}).", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"Falha ao verificar o banco ({type(exc).__name__}).", file=sys.stderr)
        return 1

    print(f"Banco conectado: {address}:{port}/{database} (usuario: {username}); Alembic: {revision}")
    if database != url.database or port != url.port or username != url.username:
        print("O banco conectado difere da configuracao; inicializacao interrompida.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
