"""Analysis and AnalysisEvidence ORM models with PostgreSQL RLS ownership."""

from enum import Enum
import uuid

from sqlalchemy import Boolean, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base, TimestampMixin


class AnalysisStatus(str, Enum):
    """Lifecycle status of an investigation/analysis record."""

    COMPLETED = "completed"
    INSUFFICIENT_DATA = "insufficient_data"
    FAILED = "failed"


class Analysis(TimestampMixin, Base):
    """Persisted root-cause investigation or diagnostic analysis for an organization."""

    __tablename__ = "analyses"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True
    )
    analysis_type: Mapped[str] = mapped_column(String(32), default="root_cause", nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    metric_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(
        String(32), default=AnalysisStatus.COMPLETED.value, nullable=False
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    findings_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    limitations_json: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)

    evidence_records = relationship(
        "AnalysisEvidence",
        back_populates="analysis",
        cascade="all, delete-orphan",
        order_by="AnalysisEvidence.created_at.asc()",
    )


class AnalysisEvidence(TimestampMixin, Base):
    """Verifiable analytical or document evidence linked to an Analysis."""

    __tablename__ = "analysis_evidence"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    analysis_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("analyses.id", ondelete="CASCADE"), index=True, nullable=False
    )
    evidence_type: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    source_ref: Mapped[str] = mapped_column(String(512), nullable=False)
    data_json: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    supports_hypothesis: Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    analysis = relationship("Analysis", back_populates="evidence_records")
