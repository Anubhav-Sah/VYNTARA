"use client";

import { FormEvent, useCallback, useEffect, useState } from "react";
import { AnalyticsChart } from "@/components/charts/AnalyticsChart";
import { StatusBadge } from "@/components/ui/StatusBadge";
import {
  createConversation,
  deleteConversation,
  fetchLLMStatus,
  listConversations,
  listMessages,
  streamMessage,
  updateConversation,
} from "@/services/chat";
import type { ChatMessage, Conversation, LLMStatus } from "@/types/chat";
import type { OrganizationSummary } from "@/types/auth";

interface ChatWorkspaceProps {
  organization: OrganizationSummary;
}

export function ChatWorkspace({ organization }: ChatWorkspaceProps) {
  const [llmStatus, setLlmStatus] = useState<LLMStatus | null>(null);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [streamingContent, setStreamingContent] = useState<string>("");
  const [prompt, setPrompt] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [editingTitle, setEditingTitle] = useState("");
  const [renaming, setRenaming] = useState(false);

  const activeConversation =
    conversations.find((c) => c.id === activeId) ?? null;

  const loadConversations = useCallback(async () => {
    setError(null);
    try {
      const [convList, status] = await Promise.all([
        listConversations(organization.id),
        fetchLLMStatus(),
      ]);
      setConversations(convList);
      setLlmStatus(status);
      setActiveId((prev) =>
        prev && convList.some((c) => c.id === prev)
          ? prev
          : convList[0]?.id ?? null
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to load conversations"
      );
    }
  }, [organization.id]);

  useEffect(() => {
    setActiveId(null);
    setMessages([]);
    void loadConversations();
  }, [loadConversations]);

  useEffect(() => {
    if (!activeId) {
      setMessages([]);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const history = await listMessages(activeId);
        if (!cancelled) {
          setMessages(history);
        }
      } catch (err) {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : "Failed to load messages"
          );
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [activeId]);

  async function handleNewConversation() {
    setError(null);
    try {
      const created = await createConversation(organization.id);
      setConversations((prev) => [created, ...prev]);
      setActiveId(created.id);
      setMessages([]);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to create conversation"
      );
    }
  }

  async function handleRenameSubmit(event: FormEvent) {
    event.preventDefault();
    if (!activeConversation || !editingTitle.trim()) return;
    setError(null);
    try {
      const updated = await updateConversation(activeConversation.id, {
        title: editingTitle.trim(),
      });
      setConversations((prev) =>
        prev.map((c) => (c.id === updated.id ? updated : c))
      );
      setRenaming(false);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to rename conversation"
      );
    }
  }

  async function handleToggleShare() {
    if (!activeConversation) return;
    setError(null);
    try {
      const updated = await updateConversation(activeConversation.id, {
        is_shared: !activeConversation.is_shared,
      });
      setConversations((prev) =>
        prev.map((c) => (c.id === updated.id ? updated : c))
      );
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to update sharing"
      );
    }
  }

  async function handleDelete(convId: string) {
    setError(null);
    try {
      await deleteConversation(convId);
      const remaining = conversations.filter((c) => c.id !== convId);
      setConversations(remaining);
      if (activeId === convId) {
        setActiveId(remaining[0]?.id ?? null);
        setMessages([]);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Failed to delete conversation"
      );
    }
  }

  async function handleSend(event: FormEvent) {
    event.preventDefault();
    const cleanPrompt = prompt.trim();
    if (!cleanPrompt || sending) return;

    setSending(true);
    setError(null);
    setStreamingContent("");

    try {
      let targetId = activeId;
      if (!targetId) {
        const created = await createConversation(organization.id);
        setConversations((prev) => [created, ...prev]);
        setActiveId(created.id);
        targetId = created.id;
      }

      setPrompt("");
      let accumulated = "";

      await streamMessage(targetId, cleanPrompt, {
        onUserMessage: (userMsg) => {
          setMessages((prev) => [...prev, userMsg]);
        },
        onToken: (delta) => {
          accumulated += delta;
          setStreamingContent(accumulated);
        },
        onDone: (assistantMsg) => {
          setStreamingContent("");
          setMessages((prev) => [...prev, assistantMsg]);
          void loadConversations();
        },
        onError: (msg) => {
          setStreamingContent("");
          setError(msg);
        },
      });
    } catch (err) {
      setStreamingContent("");
      setError(err instanceof Error ? err.message : "Failed to send message");
    } finally {
      setSending(false);
    }
  }

  return (
    <div className="flex h-[calc(100vh-4rem)] overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm">
      <aside className="flex w-72 flex-col border-r border-slate-200 bg-slate-50">
        <div className="border-b border-slate-200 p-4">
          <button
            type="button"
            onClick={() => void handleNewConversation()}
            className="w-full rounded-lg bg-slate-900 px-3 py-2 text-sm font-medium text-white transition hover:bg-slate-800"
          >
            + New Conversation
          </button>
        </div>

        <div className="flex-1 space-y-1 overflow-y-auto p-3">
          {conversations.length === 0 ? (
            <p className="px-2 py-4 text-xs text-slate-500">
              No conversations yet. Start one to ask about {organization.name}.
            </p>
          ) : (
            conversations.map((conv) => {
              const selected = conv.id === activeId;
              return (
                <div
                  key={conv.id}
                  className={`group flex items-center justify-between rounded-lg px-3 py-2 text-sm transition ${
                    selected
                      ? "bg-white font-medium text-slate-900 shadow-sm"
                      : "text-slate-700 hover:bg-white/70"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => {
                      setActiveId(conv.id);
                      setRenaming(false);
                    }}
                    className="flex-1 truncate text-left"
                  >
                    {conv.title}
                  </button>
                  {conv.is_shared && (
                    <span className="ml-2 rounded bg-slate-200 px-1.5 py-0.5 text-[10px] text-slate-600">
                      Shared
                    </span>
                  )}
                </div>
              );
            })
          )}
        </div>

        {llmStatus && (
          <div className="border-t border-slate-200 bg-white p-3 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-medium text-slate-700">
                {llmStatus.provider} · {llmStatus.model}
              </span>
              <StatusBadge
                label={llmStatus.healthy ? "Online" : "Offline"}
                variant={llmStatus.healthy ? "ok" : "offline"}
              />
            </div>
          </div>
        )}
      </aside>

      <div className="flex flex-1 flex-col">
        <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-6 py-3">
          {activeConversation ? (
            renaming ? (
              <form
                onSubmit={(e) => void handleRenameSubmit(e)}
                className="flex flex-1 items-center gap-2"
              >
                <input
                  type="text"
                  value={editingTitle}
                  onChange={(e) => setEditingTitle(e.target.value)}
                  className="flex-1 rounded border border-slate-300 px-2.5 py-1 text-sm"
                  autoFocus
                />
                <button
                  type="submit"
                  className="rounded bg-slate-900 px-3 py-1 text-xs font-medium text-white"
                >
                  Save
                </button>
                <button
                  type="button"
                  onClick={() => setRenaming(false)}
                  className="text-xs text-slate-500"
                >
                  Cancel
                </button>
              </form>
            ) : (
              <>
                <div>
                  <h2 className="text-sm font-semibold text-slate-900">
                    {activeConversation.title}
                  </h2>
                  <p className="text-xs text-slate-500">
                    Workspace: {organization.name}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setEditingTitle(activeConversation.title);
                      setRenaming(true);
                    }}
                    className="rounded border border-slate-300 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-50"
                  >
                    Rename
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleToggleShare()}
                    className="rounded border border-slate-300 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-50"
                  >
                    {activeConversation.is_shared ? "Make Private" : "Share"}
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleDelete(activeConversation.id)}
                    className="rounded border border-rose-200 px-2.5 py-1 text-xs text-rose-600 hover:bg-rose-50"
                  >
                    Delete
                  </button>
                </div>
              </>
            )
          ) : (
            <div>
              <h2 className="text-sm font-semibold text-slate-900">
                Universal Company Chat
              </h2>
              <p className="text-xs text-slate-500">
                Conversations share centralized access to {organization.name}{" "}
                knowledge.
              </p>
            </div>
          )}
        </header>

        {error && (
          <div className="mx-6 mt-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs text-rose-700">
            {error}
          </div>
        )}

        <div className="flex-1 space-y-4 overflow-y-auto px-6 py-5">
          {messages.length === 0 && !streamingContent ? (
            <div className="mx-auto max-w-lg py-12 text-center text-sm text-slate-500">
              Ask a question below to start a persisted conversation for{" "}
              <span className="font-medium text-slate-800">
                {organization.name}
              </span>
              .
            </div>
          ) : (
            <>
              {messages.map((msg) => {
                const citations = Array.isArray(msg.metadata_json?.citations)
                  ? msg.metadata_json.citations
                  : [];
                const analytics = msg.metadata_json?.analytics ?? null;
                const investigation = msg.metadata_json?.investigation ?? null;
                return (
                  <div
                    key={msg.id}
                    className={`flex ${
                      msg.role === "user" ? "justify-end" : "justify-start"
                    }`}
                  >
                    <div
                      className={`max-w-2xl rounded-xl px-4 py-3 text-sm ${
                        msg.role === "user"
                          ? "whitespace-pre-wrap bg-slate-900 text-white"
                          : "border border-slate-200 bg-slate-50 text-slate-800"
                      }`}
                    >
                      <div className="whitespace-pre-wrap">{msg.content}</div>

                      {msg.role === "assistant" && analytics && (
                        <div className="mt-3 space-y-2.5 border-t border-slate-200 pt-2.5">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                              Verified Analytics ({analytics.row_count} rows)
                            </p>
                            {analytics.datasets_used.length > 0 && (
                              <span className="font-mono text-[11px] text-slate-500">
                                {analytics.datasets_used
                                  .map((d) => `${d.table_name} v${d.version}`)
                                  .join(", ")}
                              </span>
                            )}
                          </div>

                          {analytics.chart_spec && analytics.rows.length >= 2 && (
                            <AnalyticsChart
                              spec={analytics.chart_spec}
                              rows={analytics.rows}
                            />
                          )}

                          {analytics.rows.length > 0 && (
                            <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white">
                              <table className="w-full text-left text-xs">
                                <thead className="border-b border-slate-200 bg-slate-50 text-slate-600">
                                  <tr>
                                    {analytics.columns.map((col) => (
                                      <th key={col} className="px-2.5 py-1.5 font-medium">
                                        {col}
                                      </th>
                                    ))}
                                  </tr>
                                </thead>
                                <tbody className="divide-y divide-slate-100">
                                  {analytics.rows.slice(0, 20).map((row, rIdx) => (
                                    <tr key={rIdx}>
                                      {analytics.columns.map((col) => (
                                        <td
                                          key={col}
                                          className="whitespace-nowrap px-2.5 py-1.5 text-slate-700"
                                        >
                                          {row[col] === null || row[col] === undefined
                                            ? "—"
                                            : String(row[col])}
                                        </td>
                                      ))}
                                    </tr>
                                  ))}
                                </tbody>
                              </table>
                            </div>
                          )}

                          <details className="text-[11px] text-slate-600">
                            <summary className="cursor-pointer font-medium text-slate-700">
                              View executed read-only SQL
                            </summary>
                            <pre className="mt-1 overflow-x-auto rounded border border-slate-200 bg-white p-2 font-mono text-[11px] text-slate-800">
                              {analytics.executed_sql}
                            </pre>
                          </details>
                        </div>
                      )}

                      {msg.role === "assistant" && investigation && (
                        <div className="mt-3 rounded-lg border border-slate-200 bg-white p-3 text-xs text-slate-700">
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-semibold text-slate-900">
                              Root-Cause Investigation ({investigation.metric_name ?? "Metric"})
                            </span>
                            <a
                              href="/investigations"
                              className="font-medium text-slate-900 underline"
                            >
                              Open Full Report
                            </a>
                          </div>
                          {investigation.hypotheses &&
                            investigation.hypotheses.length > 0 && (
                              <ul className="mt-1.5 list-disc space-y-0.5 pl-4">
                                {investigation.hypotheses.map((h, i) => (
                                  <li key={i}>
                                    {h.title} ({h.evidence_strength} evidence)
                                  </li>
                                ))}
                              </ul>
                            )}
                        </div>
                      )}

                      {msg.role === "assistant" && citations.length > 0 && (
                        <div className="mt-3 border-t border-slate-200 pt-2.5">
                          <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                            Evidence &amp; Citations
                          </p>
                          <ul className="mt-1.5 space-y-1.5">
                            {citations.map((cite) => (
                              <li
                                key={`${msg.id}-cite-${cite.index}`}
                                className="rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2 font-medium text-slate-900">
                                  <span>
                                    [{cite.index}] {cite.filename}
                                    {cite.page_number
                                      ? ` · Page ${cite.page_number}`
                                      : ""}
                                  </span>
                                  <span className="font-mono text-[11px] text-slate-500">
                                    score {cite.score.toFixed(2)}
                                  </span>
                                </div>
                                <p className="mt-1 line-clamp-2 text-[11px] text-slate-600">
                                  {cite.excerpt}
                                </p>
                              </li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  </div>
                );
              })}
              {streamingContent && (
                <div className="flex justify-start">
                  <div className="max-w-2xl whitespace-pre-wrap rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm text-slate-800">
                    {streamingContent}
                    <span className="ml-1 inline-block h-4 w-1.5 animate-pulse bg-slate-500 align-middle" />
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        <form
          onSubmit={(e) => void handleSend(e)}
          className="border-t border-slate-200 p-4"
        >
          <div className="flex gap-3">
            <input
              type="text"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder={`Ask Vyntara about ${organization.name}...`}
              disabled={sending}
              className="flex-1 rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-slate-500 focus:outline-none disabled:bg-slate-50"
            />
            <button
              type="submit"
              disabled={sending || !prompt.trim()}
              className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white transition hover:bg-slate-800 disabled:opacity-50"
            >
              {sending ? "Streaming..." : "Send"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
