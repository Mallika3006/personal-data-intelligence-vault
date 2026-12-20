import React, { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Bot,
  ChevronDown,
  ChevronUp,
  Loader2,
  Plus,
  Send,
  User as UserIcon,
} from "lucide-react";
import { Link, useSearchParams } from "react-router-dom";
import { chatApi, collectionsApi, documentsApi } from "../api/endpoints";
import { Card, EmptyState, ErrorState, LoadingState } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../context/ToastContext";
import type {
  ChatMessage,
  CollectionItem,
  Conversation,
  DocumentItem,
} from "../types/api";
import { extractApiError, formatPageRange } from "../utils/format";

export function AssistantPage() {
  const { user } = useAuth();
  const { showToast } = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const justCreatedConvIdRef = useRef<string | null>(null);

  const initialConvId = searchParams.get("conversationId") || "";
  const initialDocId = searchParams.get("documentId") || "";
  const initialColId = searchParams.get("collectionId") || "";

  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [collections, setCollections] = useState<CollectionItem[]>([]);

  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [scopeType, setScopeType] = useState<"all" | "document" | "collection" | "documents">(
    initialDocId ? "document" : initialColId ? "collection" : "all"
  );
  const [selectedDocId, setSelectedDocId] = useState(initialDocId);
  const [selectedColId, setSelectedColId] = useState(initialColId);
  const [selectedDocIds, setSelectedDocIds] = useState<string[]>([]);

  const [question, setQuestion] = useState("");
  const [loadingConv, setLoadingConv] = useState(Boolean(initialConvId));
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedSources, setExpandedSources] = useState<Record<string, boolean>>({});

  useEffect(() => {
    void Promise.all([
      documentsApi.list({ status: "completed", limit: 100 }),
      collectionsApi.list(100, 0),
    ])
      .then(([dRes, cRes]) => {
        setDocs(dRes.items);
        setCollections(cRes.items);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!initialConvId) {
      setConversation(null);
      setMessages([]);
      setLoadingConv(false);
      return;
    }
    if (justCreatedConvIdRef.current === initialConvId) {
      justCreatedConvIdRef.current = null;
      return;
    }
    setLoadingConv(true);
    setError(null);
    void chatApi
      .getConversation(initialConvId)
      .then((detail) => {
        setConversation(detail);
        setMessages(detail.messages);
        if (detail.scope_type !== "detached") {
          setScopeType(detail.scope_type);
        }
        if (detail.document_id) setSelectedDocId(detail.document_id);
        if (detail.collection_id) setSelectedColId(detail.collection_id);
        if (detail.scoped_document_ids.length > 0) {
          setSelectedDocIds(detail.scoped_document_ids);
        }
      })
      .catch((err) => {
        setError(extractApiError(err, "Unable to load conversation."));
      })
      .finally(() => setLoadingConv(false));
  }, [initialConvId]);

  const startNewChat = () => {
    setConversation(null);
    setMessages([]);
    setSearchParams({});
  };

  const toggleMultiDoc = (id: string) => {
    setSelectedDocIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]
    );
  };

  const handleSend = async (e: React.FormEvent) => {
    e.preventDefault();
    const q = question.trim();
    if (!q || sending) return;

    if (!conversation) {
      if (scopeType === "document" && !selectedDocId) {
        showToast("error", "Select a document", "Choose a document for document-specific chat.");
        return;
      }
      if (scopeType === "collection" && !selectedColId) {
        showToast("error", "Select a collection", "Choose a collection for collection chat.");
        return;
      }
      if (scopeType === "documents" && selectedDocIds.length === 0) {
        showToast("error", "Select documents", "Choose one or more documents.");
        return;
      }
    }

    setSending(true);
    setError(null);
    try {
      const preferredTopK = Number(user?.preferences?.default_top_k || 0);
      const validTopK =
        Number.isFinite(preferredTopK) && preferredTopK >= 3 && preferredTopK <= 15
          ? preferredTopK
          : undefined;
      const turn = conversation
        ? await chatApi.sendMessage(conversation.id, q, validTopK)
        : await chatApi.ask({
            question: q,
            scope_type: scopeType,
            document_id: scopeType === "document" ? selectedDocId : undefined,
            collection_id: scopeType === "collection" ? selectedColId : undefined,
            document_ids: scopeType === "documents" ? selectedDocIds : undefined,
            ...(validTopK ? { top_k: validTopK } : {}),
          });

      setConversation(turn.conversation);
      setMessages((prev) => [...prev, turn.user_message, turn.assistant_message]);
      setExpandedSources((prev) => ({ ...prev, [turn.assistant_message.id]: true }));
      setQuestion("");
      if (!initialConvId) {
        justCreatedConvIdRef.current = turn.conversation.id;
        setSearchParams({ conversationId: turn.conversation.id });
      }
    } catch (err) {
      const msg = extractApiError(err, "Failed to get AI response.");
      setError(msg);
      showToast("error", "Assistant Error", msg);
    } finally {
      setSending(false);
    }
  };

  if (loadingConv) return <LoadingState label="Loading conversation..." />;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">AI Assistant</h1>
          <p className="text-sm text-slate-500">
            Evidence-grounded RAG Q&A with verifiable source citations and page numbers.
          </p>
        </div>
        <button
          type="button"
          onClick={startNewChat}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
        >
          <Plus className="h-4 w-4" />
          New Conversation
        </button>
      </div>

      <Card className="p-4">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-xs font-semibold text-slate-600">Knowledge Scope:</span>
          <select
            aria-label="Conversation scope"
            disabled={conversation !== null}
            value={scopeType}
            onChange={(e) =>
              setScopeType(e.target.value as "all" | "document" | "collection" | "documents")
            }
            className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-800 disabled:bg-slate-100"
          >
            <option value="all">All Indexed Documents</option>
            <option value="document">Single Document</option>
            <option value="collection">Collection</option>
            <option value="documents">Selected Multi-Document</option>
          </select>

          {scopeType === "document" && (
            <select
              aria-label="Select document"
              disabled={conversation !== null}
              value={selectedDocId}
              onChange={(e) => setSelectedDocId(e.target.value)}
              className="min-w-56 rounded-xl border border-slate-200 px-3 py-1.5 text-xs text-slate-800 disabled:bg-slate-100"
            >
              <option value="">Choose a document...</option>
              {docs.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title}
                </option>
              ))}
            </select>
          )}

          {scopeType === "collection" && (
            <select
              aria-label="Select collection"
              disabled={conversation !== null}
              value={selectedColId}
              onChange={(e) => setSelectedColId(e.target.value)}
              className="min-w-56 rounded-xl border border-slate-200 px-3 py-1.5 text-xs text-slate-800 disabled:bg-slate-100"
            >
              <option value="">Choose a collection...</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name} ({c.document_count})
                </option>
              ))}
            </select>
          )}

          {conversation && (
            <span className="ml-auto rounded-full bg-indigo-50 px-3 py-1 text-[11px] font-semibold text-indigo-700">
              Active: {conversation.title}
            </span>
          )}
        </div>

        {scopeType === "documents" && !conversation && (
          <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-3">
            {docs.length === 0 ? (
              <span className="text-xs text-slate-400">No completed documents available.</span>
            ) : (
              docs.map((d) => {
                const checked = selectedDocIds.includes(d.id);
                return (
                  <button
                    key={d.id}
                    type="button"
                    onClick={() => toggleMultiDoc(d.id)}
                    className={`rounded-lg border px-2.5 py-1 text-xs font-medium ${
                      checked
                        ? "border-indigo-500 bg-indigo-50 text-indigo-700"
                        : "border-slate-200 bg-white text-slate-600"
                    }`}
                  >
                    {d.title}
                  </button>
                );
              })
            )}
          </div>
        )}
      </Card>

      {conversation?.scope_type === "detached" && (
        <div className="flex items-center gap-2 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-xs text-amber-900">
          <AlertTriangle className="h-4 w-4 shrink-0 text-amber-700" />
          <span>
            This conversation&apos;s underlying document or collection was deleted. Historical messages remain readable, or start a new conversation.
          </span>
        </div>
      )}

      {error && <ErrorState message={error} />}

      <Card className="flex min-h-[420px] flex-col justify-between p-5">
        <div className="space-y-4 overflow-y-auto pb-4">
          {messages.length === 0 ? (
            <EmptyState
              title="Ask a question about your documents"
              description="Answers are strictly grounded in retrieved chunks with verifiable citations and page references."
            />
          ) : (
            messages.map((msg) => {
              const isUser = msg.role === "user";
              const isExpanded = expandedSources[msg.id] ?? false;

              return (
                <div
                  key={msg.id}
                  className={`flex gap-3 ${isUser ? "justify-end" : "justify-start"}`}
                >
                  {!isUser && (
                    <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-indigo-600 text-white">
                      <Bot className="h-4 w-4" />
                    </div>
                  )}

                  <div
                    className={`max-w-3xl rounded-2xl px-4 py-3 text-sm ${
                      isUser
                        ? "bg-indigo-600 text-white"
                        : "border border-slate-200 bg-slate-50 text-slate-800"
                    }`}
                  >
                    {msg.insufficient_evidence && (
                      <div className="mb-2 inline-flex items-center gap-1.5 rounded-full bg-amber-100 px-2.5 py-0.5 text-[11px] font-semibold text-amber-900">
                        <AlertTriangle className="h-3 w-3" />
                        Insufficient Evidence
                      </div>
                    )}
                    <p className="whitespace-pre-wrap leading-relaxed">{msg.content}</p>

                    {!isUser && (msg.model_name || msg.latency_ms !== null) && (
                      <p className="mt-2 text-[11px] text-slate-400">
                        {msg.model_name || "RAG Engine"}
                        {msg.latency_ms !== null ? ` · ${msg.latency_ms} ms` : ""}
                        {msg.completion_tokens !== null ? ` · ${msg.completion_tokens} tok` : ""}
                      </p>
                    )}

                    {!isUser && msg.sources.length > 0 && (
                      <div className="mt-3 border-t border-slate-200/80 pt-2.5">
                        <button
                          type="button"
                          onClick={() =>
                            setExpandedSources((prev) => ({
                              ...prev,
                              [msg.id]: !isExpanded,
                            }))
                          }
                          className="inline-flex items-center gap-1.5 text-xs font-semibold text-indigo-700 hover:text-indigo-800"
                        >
                          <BookOpen className="h-3.5 w-3.5" />
                          Sources ({msg.sources.length})
                          {isExpanded ? (
                            <ChevronUp className="h-3.5 w-3.5" />
                          ) : (
                            <ChevronDown className="h-3.5 w-3.5" />
                          )}
                        </button>

                        {isExpanded && (
                          <div className="mt-2 space-y-2">
                            {msg.sources.map((src) => (
                              <div
                                key={src.id}
                                className="rounded-xl border border-slate-200 bg-white p-3 text-xs"
                              >
                                <div className="flex flex-wrap items-center justify-between gap-2">
                                  <div className="flex items-center gap-2">
                                    <span className="rounded bg-indigo-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                                      [{src.citation_index}]
                                    </span>
                                    {src.document_id ? (
                                      <Link
                                        to={`/documents/${src.document_id}`}
                                        className="font-semibold text-slate-900 hover:text-indigo-600"
                                      >
                                        {src.document_title}
                                      </Link>
                                    ) : (
                                      <span className="font-semibold text-slate-700">
                                        {src.document_title}
                                      </span>
                                    )}
                                  </div>
                                  <span className="text-[11px] font-medium text-slate-500">
                                    {formatPageRange(src.page_number, src.page_end)}
                                    {src.rerank_score !== null
                                      ? ` · Relevance ${(src.rerank_score * 100).toFixed(0)}%`
                                      : ""}
                                  </span>
                                </div>
                                <p className="mt-1.5 text-slate-600">{src.snippet}</p>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}
                  </div>

                  {isUser && (
                    <div className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-slate-200 text-slate-700">
                      <UserIcon className="h-4 w-4" />
                    </div>
                  )}
                </div>
              );
            })
          )}
        </div>

        <form
          onSubmit={(e) => void handleSend(e)}
          className="flex gap-2 border-t border-slate-100 pt-4"
        >
          <input
            type="text"
            required
            disabled={sending || conversation?.scope_type === "detached"}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder={
              conversation?.scope_type === "detached"
                ? "Conversation scope detached (read-only) — click New Conversation to continue"
                : "Ask a question or follow up on the answer above..."
            }
            className="flex-1 rounded-xl border border-slate-200 px-4 py-2.5 text-sm focus:border-indigo-500 focus:outline-none disabled:bg-slate-50"
          />
          <button
            type="submit"
            disabled={sending || !question.trim() || conversation?.scope_type === "detached"}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
            Send
          </button>
        </form>
      </Card>
    </div>
  );
}
