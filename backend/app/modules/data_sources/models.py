"""DataSource and DataAsset ORM models."""

from datetime import datetime
from enum import Enum
import uuid

from sqlalchemy import BigInteger, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin


class DataSourceType(str, Enum):
    """Supported data source connector types."""

    FILE_UPLOAD = "file_upload"
    SQL_DATABASE = "sql_database"
    REST_API = "rest_api"


class DataSourceStatus(str, Enum):
    """Lifecycle status of a data source."""

    ACTIVE = "active"
    SYNCING = "syncing"
    ERROR = "error"
    ARCHIVED = "archived"


class DataSource(TimestampMixin, Base):
    """Organization-owned data source representing uploaded files or external connections."""

    __tablename__ = "data_sources"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    source_type: Mapped[str] = mapped_column(
        String(50), default=DataSourceType.FILE_UPLOAD.value, nullable=False
    )
    status: Mapped[str] = mapped_column(
        String(32), default=DataSourceStatus.ACTIVE.value, nullable=False
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    config_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    sync_interval_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)

    assets = relationship("DataAsset", back_populates="data_source", cascade="all, delete-orphan")


class DataAsset(TimestampMixin, Base):
    """Individual ingested file or synchronized asset belonging to a data source."""

    __tablename__ = "data_assets"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    data_source_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("data_sources.id", ondelete="CASCADE"), index=True, nullable=False
    )
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    original_filename: Mapped[str] = mapped_column(String(512), nullable=False)
    file_type: Mapped[str] = mapped_column(String(32), nullable=False)
    asset_kind: Mapped[str] = mapped_column(String(32), nullable=False)
    mime_type: Mapped[str | None] = mapped_column(String(128), nullable=True)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    checksum_sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    storage_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    extracted_text_key: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    data_source = relationship("DataSource", back_populates="assets")
    ingestion_jobs = relationship("IngestionJob", back_populates="data_asset", cascade="all, delete-orphan")
    datasets = relationship("Dataset", back_populates="data_asset", cascade="all, delete-orphan")
