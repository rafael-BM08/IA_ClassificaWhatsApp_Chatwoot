from sqlalchemy.sql.elements import TextClause

from app.db.migration_support import ensure_central_schema


class ConnectionStub:
    def __init__(self, schema_exists: bool) -> None:
        self.schema_exists = schema_exists
        self.statements: list[str] = []
        self.commits = 0

    def scalar(self, statement: TextClause) -> bool:
        self.statements.append(str(statement))
        return self.schema_exists

    def execute(self, statement: TextClause) -> None:
        self.statements.append(str(statement))

    def commit(self) -> None:
        self.commits += 1


def test_existing_schema_does_not_require_database_create_privilege() -> None:
    connection = ConnectionStub(schema_exists=True)

    ensure_central_schema(connection)  # type: ignore[arg-type]

    assert len(connection.statements) == 1
    assert "to_regnamespace" in connection.statements[0]
    assert connection.commits == 1


def test_missing_schema_is_created_and_committed() -> None:
    connection = ConnectionStub(schema_exists=False)

    ensure_central_schema(connection)  # type: ignore[arg-type]

    assert len(connection.statements) == 2
    assert "CREATE SCHEMA central_av" in connection.statements[1]
    assert connection.commits == 1
