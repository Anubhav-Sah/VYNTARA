export interface AnomalyFinding {
  period: string;
  value: number;
  previous_value?: number | null;
  pct_change?: number | null;
  z_score?: number | null;
  direction: "drop" | "spike";
  reason: string;
}

export interface SegmentBreakdownItem {
  dimension: string;
  segment: string;
  current_value: number;
  previous_value?: number | null;
  delta?: number | null;
  pct_change?: number | null;
}

export interface HypothesisEvaluation {
  title: string;
  explanation: string;
  supporting_evidence: string[];
  contradicting_evidence: string[];
  evidence_strength: "strong" | "moderate" | "weak";
  correlation_vs_causation_note: string;
  additional_data_required: string[];
}

export interface EvidenceRecord {
  id: string;
  organization_id: string;
  analysis_id: string;
  evidence_type: string;
  title: string;
  source_ref: string;
  data_json: Record<string, unknown>;
  supports_hypothesis: boolean | null;
  created_at: string;
}

export interface AnalysisSummary {
  id: string;
  organization_id: string;
  analysis_type: string;
  question: string;
  metric_name: string | null;
  status: string;
  summary: string;
  limitations_json: string[];
  created_at: string;
}

export interface AnalysisDetail extends AnalysisSummary {
  findings_json: {
    dataset?: {
      dataset_id: string;
      name: string;
      table_name: string;
      version: number;
    } | null;
    metric_column?: string | null;
    time_column?: string | null;
    overall_delta?: {
      previous_period: string;
      current_period: string;
      previous_value: number;
      current_value: number;
      delta: number;
      pct_change: number | null;
    } | null;
    trend_series?: Array<Record<string, unknown>>;
    anomalies?: AnomalyFinding[];
    segments?: SegmentBreakdownItem[];
    hypotheses?: HypothesisEvaluation[];
    recommended_next_checks?: string[];
  };
  evidence_records: EvidenceRecord[];
}
