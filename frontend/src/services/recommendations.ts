import { apiFetch } from "@/lib/api";
import type {
  RecommendationItem,
  RecommendationStatus,
  ReportItem,
} from "@/types/recommendations";

export async function listRecommendations(
  organizationId: string
): Promise<RecommendationItem[]> {
  return apiFetch<RecommendationItem[]>(
    `/recommendations?organization_id=${encodeURIComponent(organizationId)}`,
    { auth: true }
  );
}

export async function generateRecommendations(
  analysisId: string,
  regenerate = false
): Promise<RecommendationItem[]> {
  return apiFetch<RecommendationItem[]>(
    `/analyses/${analysisId}/recommendations`,
    {
      method: "POST",
      auth: true,
      body: JSON.stringify({ regenerate }),
    }
  );
}

export async function updateRecommendationStatus(
  recommendationId: string,
  status: RecommendationStatus
): Promise<RecommendationItem> {
  return apiFetch<RecommendationItem>(`/recommendations/${recommendationId}`, {
    method: "PATCH",
    auth: true,
    body: JSON.stringify({ status }),
  });
}

export async function listReports(
  organizationId: string
): Promise<ReportItem[]> {
  return apiFetch<ReportItem[]>(
    `/reports?organization_id=${encodeURIComponent(organizationId)}`,
    { auth: true }
  );
}

export async function createReport(input: {
  organization_id: string;
  analysis_id?: string;
  title?: string;
  report_type?: "investigation_report" | "executive_summary";
}): Promise<ReportItem> {
  return apiFetch<ReportItem>("/reports", {
    method: "POST",
    auth: true,
    body: JSON.stringify(input),
  });
}
