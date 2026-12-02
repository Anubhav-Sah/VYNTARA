export type ChatRole = "user" | "assistant" | "system";

export interface CitationReference {
  index: number;
  data_asset_id: string;
  filename: string;
  page_number?: number | null;
  chunk_index: number;
  score: number;
  excerpt: string;
}

export interface AnalyticsChartSpec {
  chart_type: "bar" | "line";
  x_key: string;
  y_keys: string[];
  title: string;
}

export interface AnalyticsPayload {
  executed_sql: string;
  columns: string[];
  rows: Record<string, unknown>[];
  row_count: number;
  datasets_used: Array<{
    dataset_id: string;
    name: string;
    table_name: string;
    version: number;
  }>;
  chart_spec: AnalyticsChartSpec | null;
  warnings: string[];
}

export interface Conversation {
  id: string;
  organization_id: string;
  created_by: string | null;
  title: string;
  is_shared: boolean;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  organization_id: string;
  conversation_id: string;
  user_id: string | null;
  role: ChatRole;
  content: string;
  metadata_json: {
    provider?: string;
    model?: string;
    intent?: string;
    citations?: CitationReference[];
    analytics?: AnalyticsPayload | null;
    analytics_error?: string;
    investigation?: {
      analysis_id: string;
      metric_name: string | null;
      status: string;
      hypotheses?: Array<{
        title: string;
        evidence_strength: string;
      }>;
    } | null;
    [key: string]: unknown;
  };
  created_at: string;
}

export interface LLMStatus {
  provider: string;
  model: string;
  healthy: boolean;
  detail: string;
}
