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
    citations?: CitationReference[];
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
