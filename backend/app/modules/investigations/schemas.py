"""Pydantic schemas for Root-Cause Investigation Engine and evidence records."""

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field


class InvestigateRequest(BaseModel):
    """Trigger a root-cause investigation or diagnostic analysis."""

    question: str = Field(min_length=4, max_length=4000)
    dataset_id: uuid.UUID | None = None
    metric_column: str | None = None
    time_column: str | None = None
    conversation_id: uuid.UUID | None = None


class AnomalyFinding(BaseModel):
    """Statistical or period-over-period anomaly detected in metric series."""

    period: str
    value: float
    previous_value: float | None = None
    pct_change: float | None = None
    z_score: float | None = None
    direction: str  # "drop" | "spike"
    reason: str


class SegmentBreakdownItem(BaseModel):
    """Segment-level contribution to metric performance or change."""

    dimension: str
    segment: str
    current_value: float
    previous_value: float | None = None
    delta: float | None = None
    pct_change: float | None = None


class HypothesisEvaluation(BaseModel):
    """Empirically tested candidate explanation separating correlation from causation."""

    title: str
    explanation: str
    supporting_evidence: list[str]
    contradicting_evidence: list[str]
    evidence_strength: str  # "strong" | "moderate" | "weak"
    correlation_vs_causation_note: str
    additional_data_required: list[str]


class EvidenceRecordResponse(BaseModel):
    """Individual verifiable evidence item linked to an investigation."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    analysis_id: uuid.UUID
    evidence_type: str
    title: str
    source_ref: str
    data_json: dict[str, Any]
    supports_hypothesis: bool | None
    created_at: datetime


class AnalysisSummaryResponse(BaseModel):
    """Compact investigation summary for lists and chat attachments."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    analysis_type: str
    question: str
    metric_name: str | None
    status: str
    summary: str
    limitations_json: list[str]
    created_at: datetime


class AnalysisDetailResponse(AnalysisSummaryResponse):
    """Full investigation findings including trends, segments, anomalies, hypotheses, and evidence."""

    findings_json: dict[str, Any]
    evidence_records: list[EvidenceRecordResponse] = Field(default_factory=list)
