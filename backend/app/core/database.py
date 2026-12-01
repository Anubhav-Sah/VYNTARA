"""SQLAlchemy engine, declarative base, and database session management."""

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base class for all ORM models."""


def create_db_engine(database_url: str | None = None, connect_timeout: int = 5) -> Engine:
    """Create a configured SQLAlchemy engine."""
    settings = get_settings()
    url = database_url or settings.database_url
    connect_args = {"connect_timeout": connect_timeout} if url.startswith("postgresql") else {}
    return create_engine(
        url,
        pool_pre_ping=settings.db_pool_pre_ping,
        echo=settings.db_echo,
        connect_args=connect_args,
    )


engine = create_db_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def get_db() -> Generator[Session, None, None]:
    """Yield a database session and ensure it is closed after the request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def check_database_health(timeout_seconds: int = 2) -> tuple[bool, str]:
    """Probe PostgreSQL connectivity with a bounded connect and query timeout."""
    probe_engine = create_db_engine(connect_timeout=timeout_seconds)
    try:
        with probe_engine.connect() as conn:
            conn.execute(text(f"SET LOCAL statement_timeout = '{timeout_seconds * 1000}'"))
            conn.execute(text("SELECT 1"))
        return True, "connected"
    except Exception as exc:
        return False, f"unavailable: {type(exc).__name__}"
    finally:
        probe_engine.dispose()
