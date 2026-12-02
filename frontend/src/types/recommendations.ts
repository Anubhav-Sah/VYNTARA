export type RecommendationPriority = "high" | "medium" | "low";
export type RecommendationStatus =
  | "proposed"
  | "accepted"
  | "in_progress"
  | "completed"
  | "dismissed";

export interface RecommendationItem {
  id: string;
  organization_id: string;
  analysis_id: string;
  problem_identified: string;
  recommended_action: string;
  rationale: string;
  supporting_evidence: string[];
  expected_benefit: string | null;
  priority: RecommendationPriority;
  potential_risks: string[];
  success_measurement: string;
  status: RecommendationStatus;
  created_at: string;
  updated_at: string;
}

export interface ReportItem {
  id: string;
  organization_id: string;
  analysis_id: string | null;
  title: string;
  report_type: string;
  content_markdown: string;
  summary_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}
