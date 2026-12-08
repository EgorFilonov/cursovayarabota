import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from sqlite3 import Connection

from fastapi import Request
from sqlalchemy import URL, create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from .models import Base


def open_database(path: Path | None = None) -> tuple[Engine, sessionmaker[Session]]:
    configured = path or Path(os.environ.get("STORE_DB_PATH", "data/store.sqlite3"))
    database = configured.resolve()
    database.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(
        URL.create("sqlite", database=database.as_posix()),
        connect_args={"check_same_thread": False, "timeout": 10},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection: Connection, _record: object) -> None:
        connection.execute("PRAGMA foreign_keys=ON")

    try:
        Base.metadata.create_all(engine)
    except Exception:
        engine.dispose()
        raise
    return engine, sessionmaker(engine, expire_on_commit=False)


def get_session(request: Request) -> Iterator[Session]:
    with request.app.state.session_factory() as session:
        yield session


@contextmanager
def write_transaction(session: Session) -> Iterator[None]:
    """Acquire the SQLite write lock before reading or changing batch balances."""
    with session.begin():
        session.execute(text("BEGIN IMMEDIATE"))
        yield
