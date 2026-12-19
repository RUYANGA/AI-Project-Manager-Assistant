"""Database engine, session factory and the FastAPI session dependency."""

from collections.abc import Iterator

from sqlalchemy import Engine, create_engine, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from src.core.config import get_settings


class Base(DeclarativeBase):
    """Base class for all ORM models."""


def _build_engine(url: str, pool_size: int = 5, max_overflow: int = 10) -> Engine:
    """PostgreSQL engine with a connection pool."""
    return create_engine(
        url,
        pool_pre_ping=True,  # drop dead connections (e.g. after a database restart)
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_recycle=1800,
    )


_settings = get_settings()
engine = _build_engine(_settings.database_url, _settings.db_pool_size, _settings.db_max_overflow)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def import_models() -> None:
    """Register every model on Base.metadata."""
    import src.project.models
    import src.user.models  # noqa: F401


def init_db(bind: Engine | None = None) -> None:
    """Create the tables that do not exist yet, exactly as the models declare them.

    Existing tables are never altered: no column is ever added, removed or changed at
    runtime. If an existing table does not match the models, startup stops with a clear
    error instead (see verify_schema).
    """
    target = bind or engine
    import_models()
    Base.metadata.create_all(bind=target)
    verify_schema(target)


class SchemaMismatchError(RuntimeError):
    """The database tables do not have the columns the models declare."""


def verify_schema(bind: Engine | None = None) -> None:
    """Read-only check that every declared column exists in the database.

    Nothing is modified. Extra columns in the database are tolerated (and ignored).
    """
    target = bind or engine
    import_models()
    inspector = inspect(target)
    problems = []
    for table in Base.metadata.sorted_tables:
        if not inspector.has_table(table.name):
            problems.append(f"table '{table.name}' is missing")
            continue
        existing = {c["name"] for c in inspector.get_columns(table.name)}
        missing = [c.name for c in table.columns if c.name not in existing]
        if missing:
            problems.append(f"table '{table.name}' is missing column(s): {', '.join(missing)}")
    if problems:
        raise SchemaMismatchError(
            "The database schema does not match the models: "
            + "; ".join(problems)
            + ". The app does not alter tables automatically: recreate the database "
            "or apply the change with a migration."
        )


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
