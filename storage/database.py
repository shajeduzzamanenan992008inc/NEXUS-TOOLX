"""SQLAlchemy 2.0 database engine, session factory, and health helpers."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base for all normalized NEXUS TOOLX ORM models."""


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_current_url: str = ""


def normalize_database_url(database_url: str) -> str:
    """Normalize provider URLs to the installed psycopg 3 driver.

    Render/Railway/Heroku style URLs use ``postgres://`` or ``postgresql://`` which
    SQLAlchemy would route to the uninstalled psycopg2 driver. This maps them to
    ``postgresql+psycopg://`` while preserving explicit driver choices.
    """
    url = database_url.strip()
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url.removeprefix("postgres://")
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url.removeprefix("postgresql://")
    return url


def _ensure_sqlite_parent(database_url: str) -> None:
    if database_url.startswith("sqlite:///") and ":memory:" not in database_url:
        raw_path = database_url.removeprefix("sqlite:///")
        path = Path(raw_path)
        if path.parent:
            path.parent.mkdir(parents=True, exist_ok=True)


def create_db_engine(database_url: str | None = None) -> Engine:
    url = normalize_database_url(database_url or get_settings().database_url)
    _ensure_sqlite_parent(url)
    kwargs: dict[str, Any] = {"future": True, "pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    else:
        kwargs["pool_size"] = 10
        kwargs["max_overflow"] = 20

    engine = create_engine(url, **kwargs)

    if url.startswith("sqlite"):
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn: Any, _connection_record: Any) -> None:
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA synchronous=NORMAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.close()

    return engine


def get_engine(database_url: str | None = None) -> Engine:
    global _engine, _session_factory, _current_url
    target = normalize_database_url(database_url or get_settings().database_url)
    if _engine is None or _current_url != target:
        if _engine is not None:
            _engine.dispose()
        _engine = create_db_engine(target)
        _session_factory = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)
        _current_url = target
    return _engine


def get_session_factory(database_url: str | None = None) -> sessionmaker[Session]:
    get_engine(database_url)
    assert _session_factory is not None
    return _session_factory


def init_db(database_url: str | None = None) -> None:
    """Create all ORM tables when running outside Alembic bootstrap (e.g. dev/tests)."""
    import storage.models  # noqa: F401

    engine = get_engine(database_url)
    Base.metadata.create_all(bind=engine)


def dispose_db() -> None:
    global _engine, _session_factory, _current_url
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None
    _current_url = ""


@contextmanager
def session_scope(database_url: str | None = None) -> Generator[Session, None, None]:
    """Transactional context manager that commits on success and rolls back on error."""
    factory = get_session_factory(database_url)
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_db_health() -> dict[str, Any]:
    """Execute a lightweight connectivity check against the configured database."""
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "healthy", "dialect": engine.dialect.name}
    except Exception as exc:
        # /health and /ready are public; return the failure kind only, never the
        # driver message (it can contain the connection string).
        return {"status": "unhealthy", "error": type(exc).__name__}
