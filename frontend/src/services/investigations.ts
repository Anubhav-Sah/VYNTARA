import { apiFetch } from "@/lib/api";
import type {
  AnalysisDetail,
  AnalysisSummary,
} from "@/types/investigations";

export async function listAnalyses(
  organizationId: string
): Promise<AnalysisSummary[]> {
  return apiFetch<AnalysisSummary[]>(
    `/organizations/${organizationId}/analyses`,
    { auth: true }
  );
}

export async function runInvestigation(
  organizationId: string,
  input: { question: string; dataset_id?: string }
): Promise<AnalysisDetail> {
  return apiFetch<AnalysisDetail>(
    `/organizations/${organizationId}/investigate`,
    {
      method: "POST",
      auth: true,
      body: JSON.stringify(input),
    }
  );
}

export async function fetchAnalysisDetail(
  analysisId: string
): Promise<AnalysisDetail> {
  return apiFetch<AnalysisDetail>(`/analyses/${analysisId}`, { auth: true });
}
