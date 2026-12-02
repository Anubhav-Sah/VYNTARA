import { ApiError, apiFetch, getApiBaseUrl } from "@/lib/api";
import { getAccessToken } from "@/lib/auth";
import type { ChatMessage, Conversation, LLMStatus } from "@/types/chat";

export async function fetchLLMStatus(): Promise<LLMStatus> {
  return apiFetch<LLMStatus>("/llm/status", { auth: true });
}

export async function listConversations(
  organizationId: string
): Promise<Conversation[]> {
  return apiFetch<Conversation[]>(
    `/organizations/${organizationId}/conversations`,
    { auth: true }
  );
}

export async function createConversation(
  organizationId: string,
  input: { title?: string; is_shared?: boolean } = {}
): Promise<Conversation> {
  return apiFetch<Conversation>(
    `/organizations/${organizationId}/conversations`,
    {
      method: "POST",
      auth: true,
      body: JSON.stringify({
        title: input.title ?? "New Conversation",
        is_shared: input.is_shared ?? false,
      }),
    }
  );
}

export async function updateConversation(
  conversationId: string,
  input: { title?: string; is_shared?: boolean }
): Promise<Conversation> {
  return apiFetch<Conversation>(`/conversations/${conversationId}`, {
    method: "PATCH",
    auth: true,
    body: JSON.stringify(input),
  });
}

export async function deleteConversation(conversationId: string): Promise<void> {
  return apiFetch<void>(`/conversations/${conversationId}`, {
    method: "DELETE",
    auth: true,
  });
}

export async function listMessages(
  conversationId: string
): Promise<ChatMessage[]> {
  return apiFetch<ChatMessage[]>(`/conversations/${conversationId}/messages`, {
    auth: true,
  });
}

interface StreamCallbacks {
  onUserMessage: (message: ChatMessage) => void;
  onToken: (delta: string) => void;
  onDone: (message: ChatMessage) => void;
  onError: (message: string) => void;
}

export async function streamMessage(
  conversationId: string,
  content: string,
  callbacks: StreamCallbacks
): Promise<void> {
  const token = getAccessToken();
  let response: Response;
  try {
    response = await fetch(
      `${getApiBaseUrl()}/conversations/${conversationId}/messages/stream`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ content }),
        cache: "no-store",
      }
    );
  } catch {
    throw new ApiError(
      `Cannot reach backend API at ${getApiBaseUrl()}. Make sure the FastAPI server is running on port 8000.`,
      0,
      "network_error"
    );
  }

  if (!response.ok || !response.body) {
    throw new ApiError(
      `Streaming request failed (${response.status})`,
      response.status
    );
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split("\n\n");
    buffer = frames.pop() ?? "";

    for (const frame of frames) {
      if (!frame.trim()) continue;
      let eventName = "message";
      const dataLines: string[] = [];
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) {
          eventName = line.slice(6).trim();
        } else if (line.startsWith("data:")) {
          dataLines.push(line.slice(5).trim());
        }
      }
      if (dataLines.length === 0) continue;

      const parsed = JSON.parse(dataLines.join("\n")) as Record<string, unknown>;
      if (eventName === "user_message") {
        callbacks.onUserMessage(parsed as unknown as ChatMessage);
      } else if (eventName === "token") {
        callbacks.onToken(String(parsed.delta ?? ""));
      } else if (eventName === "done") {
        callbacks.onDone(parsed.assistant_message as ChatMessage);
      } else if (eventName === "error") {
        callbacks.onError(String(parsed.message ?? "Streaming failed"));
      }
    }
  }
}
