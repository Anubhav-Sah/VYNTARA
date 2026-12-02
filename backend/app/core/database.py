"""SQLAlchemy engine, declarative base, database session, and RLS context management."""

from collections.abc import Generator
from datetime import datetime, timezone
import uuid

from sqlalchemy import DateTime, create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Declarative base class for all ORM models."""


class TimestampMixin:
    """Reusable UTC created/updated timestamp columns."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


def set_rls_context(
    db: Session,
    *,
    org_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    use_app_role: bool = True,
) -> None:
    """Bind transaction-local PostgreSQL RLS role and tenant/user session variables.

    All settings use PostgreSQL transaction-local (`is_local=true` / `SET LOCAL`)
    semantics so connection pooling cannot leak tenant state across requests.
    """
    if use_app_role:
        db.execute(text("SET LOCAL ROLE vyntara_app"))
    db.execute(
        text("SELECT set_config('app.current_org_id', :org_id, true)"),
        {"org_id": str(org_id) if org_id else ""},
    )
    db.execute(
        text("SELECT set_config('app.current_user_id', :user_id, true)"),
        {"user_id": str(user_id) if user_id else ""},
    )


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
