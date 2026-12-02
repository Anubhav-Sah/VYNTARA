export type ChatRole = "user" | "assistant" | "system";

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
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export interface LLMStatus {
  provider: string;
  model: string;
  healthy: boolean;
  detail: string;
}
