"""The app never alters tables: it creates them exactly as declared, or refuses to start."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, inspect, text

from src.db.session import Base, SchemaMismatchError, import_models, init_db, verify_schema

OLD_USERS_TABLE = (
    "CREATE TABLE users (id SERIAL PRIMARY KEY, email VARCHAR(254), full_name VARCHAR(120), "
    "hashed_password VARCHAR(255), is_active BOOLEAN, is_verified BOOLEAN, token_version INTEGER, "
    "last_login_at TIMESTAMPTZ, created_at TIMESTAMPTZ, updated_at TIMESTAMPTZ)"
)


def column_names(engine: Engine, table: str) -> set[str]:
    return {c["name"] for c in inspect(engine).get_columns(table)}


@pytest.fixture
def empty_db(test_engine: Engine) -> Iterator[Engine]:
    """An empty test database; the declared tables are restored afterwards."""
    import_models()
    Base.metadata.drop_all(test_engine)
    yield test_engine
    Base.metadata.drop_all(test_engine)
    with test_engine.begin() as conn:
        conn.execute(text("DROP TABLE IF EXISTS users CASCADE"))
    Base.metadata.create_all(test_engine)


def test_new_database_gets_exactly_the_declared_columns(empty_db):
    init_db(empty_db)
    for table in Base.metadata.sorted_tables:
        assert column_names(empty_db, table.name) == {c.name for c in table.columns}, table.name


def test_mismatched_table_stops_startup_and_is_not_altered(empty_db):
    with empty_db.begin() as conn:
        conn.execute(text(OLD_USERS_TABLE))
    before = column_names(empty_db, "users")

    with pytest.raises(SchemaMismatchError, match="role") as excinfo:
        init_db(empty_db)
    assert "failed_login_attempts" in str(excinfo.value)
    assert column_names(empty_db, "users") == before  # nothing was added


def test_extra_columns_in_the_database_are_tolerated(empty_db):
    init_db(empty_db)
    with empty_db.begin() as conn:
        conn.execute(text("ALTER TABLE projects ADD COLUMN legacy_note TEXT"))
    verify_schema(empty_db)  # does not raise
