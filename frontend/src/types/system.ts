export interface DependencyCheck {
  healthy: boolean;
  detail: string;
}

export interface HealthStatusResponse {
  status: string;
  app_name: string;
  version: string;
  release_line: string;
  api_version: string;
  environment: string;
  timestamp: string;
  checks: Record<string, DependencyCheck>;
}

