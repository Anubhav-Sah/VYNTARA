"""Deterministic statistical, trend, segmentation, and anomaly analysis over DuckDB."""

from dataclasses import dataclass
import math
import re
from typing import Any

from app.core.config import get_settings
from app.modules.analytics.duckdb_executor import execute_validated_query
from app.modules.analytics.schema_discovery import DiscoveredDataset
from app.modules.analytics.sql_validator import validate_read_only_sql
from app.modules.documents.schemas import RetrievedChunkResponse
from app.modules.investigations.schemas import (
    AnomalyFinding,
    HypothesisEvaluation,
    SegmentBreakdownItem,
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_ID_COL_RE = re.compile(r"(^id$|_id$|uuid|zip|postal)", re.I)
_TIME_COL_RE = re.compile(r"(date|month|quarter|period|week|year|day|time)", re.I)
_METRIC_HINT_WORDS = (
    "revenue",
    "sales",
    "retention",
    "churn",
    "cost",
    "profit",
    "margin",
    "amount",
    "total",
    "units",
    "orders",
    "customers",
    "price",
)


@dataclass(frozen=True)
class RawEvidenceItem:
    """Unsaved evidence record produced during deterministic analysis."""

    evidence_type: str
    title: str
    source_ref: str
    data_json: dict[str, Any]
    supports_hypothesis: bool | None = None


@dataclass(frozen=True)
class DeterministicInvestigationResult:
    """Verified quantitative + qualitative findings ready for synthesis and persistence."""

    status: str
    dataset: DiscoveredDataset | None
    metric_column: str | None
    time_column: str | None
    trend_series: list[dict[str, Any]]
    overall_delta: dict[str, Any] | None
    anomalies: list[AnomalyFinding]
    segments: list[SegmentBreakdownItem]
    hypotheses: list[HypothesisEvaluation]
    limitations: list[str]
    recommended_next_checks: list[str]
    evidence_items: list[RawEvidenceItem]


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _tokenize(text: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall(text.lower()) if len(t) > 1}


def select_target_dataset_and_columns(
    datasets: list[DiscoveredDataset],
    question: str,
    *,
    preferred_metric: str | None = None,
    preferred_time: str | None = None,
) -> tuple[DiscoveredDataset | None, str | None, str | None, list[str]]:
    """Select the best matching dataset, target numeric metric, time axis, and segment cols."""
    if not datasets:
        return None, None, None, []

    q_tokens = _tokenize(question)
    best_ds = datasets[0]
    best_score = -1

    for ds in datasets:
        cols_text = " ".join(c["name"] for c in ds.schema_columns)
        ds_tokens = _tokenize(f"{ds.name} {ds.table_name} {cols_text}")
        score = len(q_tokens & ds_tokens) * 3 + (1 if ds.row_count > 0 else 0)
        if score > best_score:
            best_score = score
            best_ds = ds

    numeric_cols: list[str] = []
    time_cols: list[str] = []
    segment_cols: list[str] = []

    for col in best_ds.schema_columns:
        cname = col["name"]
        ctype = col.get("data_type", "string")
        if ctype == "datetime" or (ctype == "string" and _TIME_COL_RE.search(cname)):
            time_cols.append(cname)
        elif ctype in {"integer", "float"} and not _ID_COL_RE.search(cname):
            numeric_cols.append(cname)
        elif ctype == "string" and not _ID_COL_RE.search(cname):
            segment_cols.append(cname)

    metric_col: str | None = None
    if preferred_metric and preferred_metric in {c["name"] for c in best_ds.schema_columns}:
        metric_col = preferred_metric
    elif numeric_cols:
        def _metric_rank(col_name: str) -> tuple[int, int]:
            c_tokens = _tokenize(col_name.replace("_", " "))
            q_overlap = len(q_tokens & c_tokens)
            hint_overlap = sum(1 for h in _METRIC_HINT_WORDS if h in col_name.lower())
            return (q_overlap, hint_overlap)

        metric_col = max(numeric_cols, key=_metric_rank)

    time_col: str | None = None
    if preferred_time and preferred_time in {c["name"] for c in best_ds.schema_columns}:
        time_col = preferred_time
    elif time_cols:
        time_col = time_cols[0]

    return best_ds, metric_col, time_col, segment_cols[:3]


def _run_sql(
    sql: str,
    dataset: DiscoveredDataset,
    *,
    chart_title: str = "Investigation Query",
) -> list[dict[str, Any]]:
    settings = get_settings()
    validated = validate_read_only_sql(
        sql,
        allowed_tables={dataset.table_name},
        max_rows=settings.analytics_max_rows,
    )
    res = execute_validated_query(validated, [dataset], chart_title=chart_title)
    return res.rows


def run_deterministic_investigation(
    *,
    question: str,
    datasets: list[DiscoveredDataset],
    doc_chunks: list[RetrievedChunkResponse],
    preferred_metric: str | None = None,
    preferred_time: str | None = None,
) -> DeterministicInvestigationResult:
    """Execute structured trend, segmentation, anomaly, and hypothesis checks."""
    dataset, metric_col, time_col, segment_cols = select_target_dataset_and_columns(
        datasets,
        question,
        preferred_metric=preferred_metric,
        preferred_time=preferred_time,
    )

    if dataset is None or metric_col is None:
        limitations = [
            "No structured dataset with an identifiable numeric metric was found for this organization."
        ]
        if not doc_chunks:
            limitations.append("No relevant unstructured document passages were found.")
        return DeterministicInvestigationResult(
            status="insufficient_data",
            dataset=dataset,
            metric_column=None,
            time_column=None,
            trend_series=[],
            overall_delta=None,
            anomalies=[],
            segments=[],
            hypotheses=[],
            limitations=limitations,
            recommended_next_checks=[
                "Upload a structured CSV/Excel dataset containing the business metric and period/segment columns."
            ],
            evidence_items=[],
        )

    tbl = _quote_ident(dataset.table_name)
    m_ident = _quote_ident(metric_col)
    source_label = f"{dataset.name} ({dataset.table_name} v{dataset.version})"
    limitations: list[str] = []
    evidence_items: list[RawEvidenceItem] = []

    trend_series: list[dict[str, Any]] = []
    overall_delta: dict[str, Any] | None = None
    anomalies: list[AnomalyFinding] = []
    prev_period: str | None = None
    curr_period: str | None = None

    if time_col:
        t_ident = _quote_ident(time_col)
        trend_sql = (
            f"SELECT CAST({t_ident} AS VARCHAR) AS period, "
            f"SUM({m_ident}) AS metric_total, "
            f"AVG({m_ident}) AS metric_avg, "
            f"COUNT(*) AS row_count "
            f"FROM {tbl} "
            f"WHERE {t_ident} IS NOT NULL AND {m_ident} IS NOT NULL "
            f"GROUP BY {t_ident} "
            f"ORDER BY {t_ident} ASC"
        )
        trend_series = _run_sql(trend_sql, dataset, chart_title=f"{metric_col} Trend")
        evidence_items.append(
            RawEvidenceItem(
                evidence_type="trend",
                title=f"Period trend for {metric_col} by {time_col}",
                source_ref=source_label,
                data_json={"sql": trend_sql, "rows": trend_series},
                supports_hypothesis=None,
            )
        )

        if len(trend_series) >= 2:
            prev_row = trend_series[-2]
            curr_row = trend_series[-1]
            prev_period = str(prev_row["period"])
            curr_period = str(curr_row["period"])
            prev_val = float(prev_row["metric_total"] or 0.0)
            curr_val = float(curr_row["metric_total"] or 0.0)
            delta = round(curr_val - prev_val, 4)
            pct = round((delta / abs(prev_val)) * 100, 2) if prev_val != 0 else None
            overall_delta = {
                "previous_period": prev_period,
                "current_period": curr_period,
                "previous_value": prev_val,
                "current_value": curr_val,
                "delta": delta,
                "pct_change": pct,
            }

            totals = [float(r["metric_total"] or 0.0) for r in trend_series]
            mean_val = sum(totals) / len(totals)
            variance = sum((x - mean_val) ** 2 for x in totals) / len(totals)
            std_dev = math.sqrt(variance)

            for idx, row in enumerate(trend_series):
                val = float(row["metric_total"] or 0.0)
                z_score = round((val - mean_val) / std_dev, 2) if std_dev > 0 else 0.0
                prev_v = float(trend_series[idx - 1]["metric_total"] or 0.0) if idx > 0 else None
                pop_pct = (
                    round(((val - prev_v) / abs(prev_v)) * 100, 2)
                    if prev_v is not None and prev_v != 0
                    else None
                )
                is_z_anomaly = abs(z_score) >= 1.3 and len(trend_series) >= 3
                is_pop_anomaly = pop_pct is not None and abs(pop_pct) >= 15.0
                if is_z_anomaly or is_pop_anomaly:
                    direction = "drop" if ((pop_pct is not None and pop_pct < 0) or z_score < 0) else "spike"
                    anomalies.append(
                        AnomalyFinding(
                            period=str(row["period"]),
                            value=val,
                            previous_value=prev_v,
                            pct_change=pop_pct,
                            z_score=z_score,
                            direction=direction,
                            reason=(
                                f"Period {row['period']} showed a {direction} "
                                f"(change: {pop_pct if pop_pct is not None else 'n/a'}%, z-score: {z_score})."
                            ),
                        )
                    )
        else:
            limitations.append(
                f"Only {len(trend_series)} period(s) found in '{time_col}'; need >= 2 periods for trend comparison."
            )
    else:
        baseline_sql = (
            f"SELECT SUM({m_ident}) AS metric_total, AVG({m_ident}) AS metric_avg, "
            f"MIN({m_ident}) AS metric_min, MAX({m_ident}) AS metric_max, COUNT(*) AS row_count "
            f"FROM {tbl} WHERE {m_ident} IS NOT NULL"
        )
        baseline_rows = _run_sql(baseline_sql, dataset, chart_title=f"{metric_col} Baseline")
        evidence_items.append(
            RawEvidenceItem(
                evidence_type="sql_metric",
                title=f"Baseline summary for {metric_col}",
                source_ref=source_label,
                data_json={"sql": baseline_sql, "rows": baseline_rows},
                supports_hypothesis=None,
            )
        )
        limitations.append(
            "No time/period column was detected; historical vs. current trend comparison could not be computed."
        )

    if anomalies:
        evidence_items.append(
            RawEvidenceItem(
                evidence_type="anomaly",
                title=f"Detected {len(anomalies)} period anomaly/anomalies in {metric_col}",
                source_ref=source_label,
                data_json={"anomalies": [a.model_dump() for a in anomalies]},
                supports_hypothesis=True,
            )
        )

    # Segmentation breakdown across up to 3 categorical columns
    segments: list[SegmentBreakdownItem] = []
    for seg_col in segment_cols:
        s_ident = _quote_ident(seg_col)
        if prev_period and curr_period and time_col:
            t_ident = _quote_ident(time_col)
            safe_prev = prev_period.replace("'", "''")
            safe_curr = curr_period.replace("'", "''")
            seg_sql = (
                f"SELECT CAST({s_ident} AS VARCHAR) AS segment, "
                f"COALESCE(SUM(CASE WHEN CAST({t_ident} AS VARCHAR) = '{safe_curr}' THEN {m_ident} ELSE 0 END), 0) AS curr_val, "
                f"COALESCE(SUM(CASE WHEN CAST({t_ident} AS VARCHAR) = '{safe_prev}' THEN {m_ident} ELSE 0 END), 0) AS prev_val "
                f"FROM {tbl} WHERE {s_ident} IS NOT NULL "
                f"GROUP BY {s_ident} "
                f"ORDER BY (curr_val - prev_val) ASC"
            )
            seg_rows = _run_sql(seg_sql, dataset, chart_title=f"{metric_col} by {seg_col}")
            for row in seg_rows:
                curr_v = float(row["curr_val"] or 0.0)
                prev_v = float(row["prev_val"] or 0.0)
                delta_v = round(curr_v - prev_v, 4)
                pct_v = round((delta_v / abs(prev_v)) * 100, 2) if prev_v != 0 else None
                segments.append(
                    SegmentBreakdownItem(
                        dimension=seg_col,
                        segment=str(row["segment"]),
                        current_value=curr_v,
                        previous_value=prev_v,
                        delta=delta_v,
                        pct_change=pct_v,
                    )
                )
        else:
            seg_sql = (
                f"SELECT CAST({s_ident} AS VARCHAR) AS segment, SUM({m_ident}) AS curr_val "
                f"FROM {tbl} WHERE {s_ident} IS NOT NULL "
                f"GROUP BY {s_ident} ORDER BY curr_val ASC"
            )
            seg_rows = _run_sql(seg_sql, dataset, chart_title=f"{metric_col} by {seg_col}")
            for row in seg_rows:
                segments.append(
                    SegmentBreakdownItem(
                        dimension=seg_col,
                        segment=str(row["segment"]),
                        current_value=float(row["curr_val"] or 0.0),
                    )
                )

        evidence_items.append(
            RawEvidenceItem(
                evidence_type="segmentation",
                title=f"Segment breakdown of {metric_col} by {seg_col}",
                source_ref=source_label,
                data_json={"dimension": seg_col, "sql": seg_sql, "rows": seg_rows},
                supports_hypothesis=None,
            )
        )

    # Evaluate hypotheses empirically with supporting & contradicting evidence
    hypotheses: list[HypothesisEvaluation] = []

    # 1. Segment driver hypothesis
    declining_segments = [s for s in segments if s.delta is not None and s.delta < 0]
    growing_segments = [s for s in segments if s.delta is not None and s.delta > 0]
    if declining_segments:
        worst = min(declining_segments, key=lambda s: s.delta or 0.0)
        total_drop = abs(overall_delta["delta"]) if overall_delta and overall_delta["delta"] < 0 else None
        share_note = ""
        share_ratio = 0.0
        if total_drop and total_drop > 0 and worst.delta is not None:
            share_ratio = min(1.0, abs(worst.delta) / total_drop)
            share_note = f" (~{round(share_ratio * 100, 1)}% of the overall net decline)"

        supporting = [
            f"{worst.dimension}='{worst.segment}' changed from {worst.previous_value} to {worst.current_value} "
            f"(delta {worst.delta}, {worst.pct_change}%){share_note}."
        ]
        # Check if any retrieved document mentions the worst segment
        matching_docs = [
            c for c in doc_chunks if worst.segment.lower() in c.content.lower()
        ]
        for doc in matching_docs[:2]:
            page_txt = f" p.{doc.page_number}" if doc.page_number else ""
            supporting.append(
                f"Document `{doc.filename}`{page_txt} references '{worst.segment}': \"{doc.content[:180]}\""
            )

        contradicting: list[str] = []
        same_dim_growing = [
            s for s in growing_segments if s.dimension == worst.dimension
        ]
        for g in same_dim_growing[:2]:
            contradicting.append(
                f"Other {g.dimension} '{g.segment}' increased from {g.previous_value} to {g.current_value} "
                f"(+{g.delta}, +{g.pct_change}%), showing the decline is localized rather than company-wide."
            )
        if not same_dim_growing:
            other_declining = [
                s for s in declining_segments
                if s.dimension == worst.dimension and s.segment != worst.segment
            ]
            if other_declining:
                contradicting.append(
                    f"Other {worst.dimension} values ({', '.join(s.segment for s in other_declining[:2])}) "
                    "also declined, indicating a broader factor beyond a single segment."
                )

        strength = "strong" if (share_ratio >= 0.5 and matching_docs) else ("moderate" if share_ratio >= 0.35 or matching_docs else "weak")
        hypotheses.append(
            HypothesisEvaluation(
                title=f"Concentrated Decline in {worst.dimension}: {worst.segment}",
                explanation=(
                    f"The sharpest drop in `{metric_col}` occurred in `{worst.dimension} = {worst.segment}`."
                ),
                supporting_evidence=supporting,
                contradicting_evidence=contradicting,
                evidence_strength=strength,
                correlation_vs_causation_note=(
                    "Segment breakdown establishes statistical contribution to the decline, not standalone root causation."
                ),
                additional_data_required=[
                    f"Operational, pricing, or customer-level logs specifically filtered for {worst.dimension}='{worst.segment}'."
                ],
            )
        )
    elif segments:
        lowest = min(segments, key=lambda s: s.current_value)
        highest = max(segments, key=lambda s: s.current_value)
        hypotheses.append(
            HypothesisEvaluation(
                title=f"Underperformance in {lowest.dimension}: {lowest.segment}",
                explanation=(
                    f"Without multi-period history, `{lowest.dimension} = {lowest.segment}` shows the lowest `{metric_col}` ({lowest.current_value})."
                ),
                supporting_evidence=[
                    f"{lowest.dimension}='{lowest.segment}' recorded {lowest.current_value} vs. {highest.segment} at {highest.current_value}."
                ],
                contradicting_evidence=[
                    "Baseline snapshot cannot confirm whether this segment recently declined or was historically smaller."
                ],
                evidence_strength="weak",
                correlation_vs_causation_note="Static cross-sectional comparison only; historical periods are needed to confirm change.",
                additional_data_required=[f"Multi-period records for `{metric_col}` over time."],
            )
        )

    # 2. Secondary metric (volume/cost/customers) check if available
    other_numeric = [
        c["name"]
        for c in dataset.schema_columns
        if c.get("data_type") in {"integer", "float"}
        and c["name"] != metric_col
        and not _ID_COL_RE.search(c["name"])
    ]
    if other_numeric and prev_period and curr_period and time_col:
        sec_col = other_numeric[0]
        sec_ident = _quote_ident(sec_col)
        t_ident = _quote_ident(time_col)
        safe_prev = prev_period.replace("'", "''")
        safe_curr = curr_period.replace("'", "''")
        sec_sql = (
            f"SELECT CAST({t_ident} AS VARCHAR) AS period, SUM({sec_ident}) AS sec_total "
            f"FROM {tbl} WHERE CAST({t_ident} AS VARCHAR) IN ('{safe_prev}', '{safe_curr}') "
            f"GROUP BY {t_ident} ORDER BY {t_ident} ASC"
        )
        sec_rows = _run_sql(sec_sql, dataset, chart_title=f"{sec_col} Comparison")
        if len(sec_rows) == 2:
            sec_prev = float(sec_rows[0]["sec_total"] or 0.0)
            sec_curr = float(sec_rows[1]["sec_total"] or 0.0)
            sec_delta = round(sec_curr - sec_prev, 4)
            sec_pct = round((sec_delta / abs(sec_prev)) * 100, 2) if sec_prev != 0 else None
            main_dir = -1 if (overall_delta and overall_delta["delta"] < 0) else 1
            sec_dir = -1 if sec_delta < 0 else 1

            supporting_sec = []
            contradicting_sec = []
            if sec_delta != 0 and sec_dir == main_dir:
                supporting_sec.append(
                    f"Secondary metric `{sec_col}` moved in the same direction ({sec_prev} -> {sec_curr}, {sec_pct}%)."
                )
                strength_sec = "moderate"
            else:
                contradicting_sec.append(
                    f"Secondary metric `{sec_col}` moved differently ({sec_prev} -> {sec_curr}, {sec_pct}%), "
                    f"suggesting `{sec_col}` alone does not explain `{metric_col}`."
                )
                strength_sec = "weak"

            evidence_items.append(
                RawEvidenceItem(
                    evidence_type="sql_metric" if supporting_sec else "contradiction",
                    title=f"Cross-metric check: {sec_col} vs {metric_col}",
                    source_ref=source_label,
                    data_json={"sql": sec_sql, "rows": sec_rows, "pct_change": sec_pct},
                    supports_hypothesis=bool(supporting_sec),
                )
            )
            hypotheses.append(
                HypothesisEvaluation(
                    title=f"Co-movement with Secondary Metric `{sec_col}`",
                    explanation=(
                        f"Evaluated whether changes in `{sec_col}` align with the shift in `{metric_col}`."
                    ),
                    supporting_evidence=supporting_sec or ["No supporting co-movement observed."],
                    contradicting_evidence=contradicting_sec,
                    evidence_strength=strength_sec,
                    correlation_vs_causation_note="Co-movement between two metrics is correlational and does not prove causal direction.",
                    additional_data_required=[f"Granular transaction data linking `{sec_col}` and `{metric_col}`."],
                )
            )

    # 3. Document qualitative hypothesis (if RAG passages found)
    if doc_chunks:
        top_doc = doc_chunks[0]
        page_lbl = f" (page {top_doc.page_number})" if top_doc.page_number else ""
        doc_supporting = [
            f"`{c.filename}`{f' p.{c.page_number}' if c.page_number else ''} (score {c.rerank_score:.2f}): \"{c.content[:200]}\""
            for c in doc_chunks[:2]
        ]
        evidence_items.append(
            RawEvidenceItem(
                evidence_type="document",
                title=f"Qualitative document evidence from {top_doc.filename}",
                source_ref=f"{top_doc.filename}{page_lbl}",
                data_json={"content": top_doc.content, "score": top_doc.rerank_score},
                supports_hypothesis=True,
            )
        )
        hypotheses.append(
            HypothesisEvaluation(
                title=f"Operational / Qualitative Context from {top_doc.filename}",
                explanation="Internal company documents describe operational factors potentially associated with the metric change.",
                supporting_evidence=doc_supporting,
                contradicting_evidence=[
                    "Qualitative reports may reflect localized observations and require quantitative confirmation across all segments."
                ],
                evidence_strength="moderate" if top_doc.rerank_score >= 0.4 else "weak",
                correlation_vs_causation_note="Documented explanations are contextual evidence until quantitatively validated against controlled data.",
                additional_data_required=["Controlled pre/post operational timestamps matching the events in the document."],
            )
        )
    else:
        limitations.append("No relevant unstructured document passages were found to provide qualitative context.")

    limitations.append(
        "Observational correlations and segment breakdowns cannot independently prove causation without controlled experiments or external driver data."
    )

    recommended_next_checks = [
        h.additional_data_required[0] for h in hypotheses if h.additional_data_required
    ] or ["Collect additional granular driver attributes and time-series history."]

    return DeterministicInvestigationResult(
        status="completed",
        dataset=dataset,
        metric_column=metric_col,
        time_column=time_col,
        trend_series=trend_series,
        overall_delta=overall_delta,
        anomalies=anomalies,
        segments=segments,
        hypotheses=hypotheses,
        limitations=limitations,
        recommended_next_checks=recommended_next_checks,
        evidence_items=evidence_items,
    )
