"""Alembic migration environment configured from application Settings."""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import get_settings
from app.core.database import Base
from app.modules.auth.models import RefreshToken, User  # noqa: F401
from app.modules.chat.models import Conversation, Message  # noqa: F401
from app.modules.data_sources.models import DataAsset, DataSource  # noqa: F401
from app.modules.datasets.models import Dataset  # noqa: F401
from app.modules.documents.models import DocumentChunk  # noqa: F401
from app.modules.ingestion.models import IngestionJob  # noqa: F401
from app.modules.investigations.models import Analysis, AnalysisEvidence  # noqa: F401
from app.modules.members.models import OrganizationMember  # noqa: F401
from app.modules.organizations.models import Organization  # noqa: F401
from app.modules.recommendations.models import Recommendation  # noqa: F401
from app.modules.reports.models import Report  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.database_url)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()

