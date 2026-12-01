import { apiFetch } from "@/lib/api";
import type { HealthStatusResponse } from "@/types/system";

export async function fetchSystemHealth(): Promise<HealthStatusResponse> {
  return apiFetch<HealthStatusResponse>("/health");
}

