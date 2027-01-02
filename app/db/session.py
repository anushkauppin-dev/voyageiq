"""Database engine, sessions and migrations."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Iterator, Optional

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings

_lock = threading.Lock()
_engine: Optional[Engine] = None
_sessions = sessionmaker(expire_on_commit=False)


def _create_engine(url: str) -> Engine:
    parsed = make_url(url)
    if parsed.get_backend_name() != "sqlite":
        return create_engine(parsed, pool_pre_ping=True)   # survive connections dropped by the server
    if parsed.database and parsed.database != ":memory:":
        Path(parsed.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(parsed, connect_args={"timeout": 15})

    @event.listens_for(engine, "connect")
    def configure(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")       # off by default in SQLite
        connection.execute("PRAGMA journal_mode=WAL")      # readers do not wait for the writer
    return engine


def get_engine() -> Engine:
    global _engine
    with _lock:
        if _engine is None:
            _engine = _create_engine(settings.database_url.get_secret_value())
        return _engine


def dispose() -> None:
    """Close all connections (shutdown). The next use opens a new engine."""
    global _engine
    with _lock:
        if _engine is not None:
            _engine.dispose()
            _engine = None


def new_session() -> Session:
    return _sessions(bind=get_engine())


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request, rolled back unless the endpoint commits."""
    with new_session() as session:
        yield session


def migrate() -> None:
    """Bring the database to the newest schema."""
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    command.upgrade(config, "head")


def migrate_if_local() -> None:
    """SQLite is migrated at startup. Shared databases are migrated once per release instead
    (`alembic upgrade head`), not by every worker at the same time."""
    if get_engine().dialect.name == "sqlite":
        migrate()
