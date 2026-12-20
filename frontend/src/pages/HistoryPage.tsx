import React, { useCallback, useEffect, useState } from "react";
import { Edit3, MessageSquare, Search, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import { chatApi } from "../api/endpoints";
import { Card, EmptyState, ErrorState, LoadingState, Modal } from "../components/ui/Primitives";
import { useToast } from "../context/ToastContext";
import type { Conversation, ConversationScopeType } from "../types/api";
import { extractApiError, formatDateTime } from "../utils/format";

export function HistoryPage() {
  const { showToast } = useToast();
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [total, setTotal] = useState(0);
  const [q, setQ] = useState("");
  const [scopeFilter, setScopeFilter] = useState<"" | ConversationScopeType>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [renameTarget, setRenameTarget] = useState<Conversation | null>(null);
  const [renameTitle, setRenameTitle] = useState("");

  const loadHistory = useCallback(async () => {
    setError(null);
    try {
      const res = await chatApi.listConversations({
        q: q.trim() || undefined,
        scope_type: scopeFilter || undefined,
        limit: 30,
        offset: 0,
      });
      setConversations(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(extractApiError(err, "Failed to load conversation history."));
    } finally {
      setLoading(false);
    }
  }, [q, scopeFilter]);

  useEffect(() => {
    void loadHistory();
  }, [loadHistory]);

  const handleRename = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!renameTarget) return;
    try {
      await chatApi.renameConversation(renameTarget.id, renameTitle);
      showToast("success", "Conversation renamed");
      setRenameTarget(null);
      void loadHistory();
    } catch (err) {
      showToast("error", "Rename failed", extractApiError(err));
    }
  };

  const handleDelete = async (conv: Conversation) => {
    try {
      await chatApi.deleteConversation(conv.id);
      showToast("success", "Conversation deleted");
      void loadHistory();
    } catch (err) {
      showToast("error", "Delete failed", extractApiError(err));
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Chat History</h1>
          <p className="text-sm text-slate-500">
            Browse, rename, resume, or delete persistent AI conversations ({total} total).
          </p>
        </div>
        <Link
          to="/assistant"
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
        >
          <MessageSquare className="h-4 w-4" />
          New Chat
        </Link>
      </div>

      <Card className="p-4">
        <div className="flex flex-col gap-3 sm:flex-row">
          <div className="relative flex-1">
            <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Search conversations by title..."
              className="w-full rounded-xl border border-slate-200 py-2 pr-3 pl-9 text-xs focus:border-indigo-500 focus:outline-none"
            />
          </div>
          <select
            aria-label="Filter scope"
            value={scopeFilter}
            onChange={(e) => setScopeFilter(e.target.value as "" | ConversationScopeType)}
            className="rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-700"
          >
            <option value="">All Scopes</option>
            <option value="all">All Documents</option>
            <option value="document">Single Document</option>
            <option value="collection">Collection</option>
            <option value="documents">Multi-Document</option>
            <option value="detached">Detached</option>
          </select>
        </div>
      </Card>

      {loading ? (
        <LoadingState label="Loading chat history..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void loadHistory()} />
      ) : conversations.length === 0 ? (
        <EmptyState
          title="No saved conversations yet"
          description="Start asking questions in the AI Assistant to build a searchable conversation history."
          action={
            <Link
              to="/assistant"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
            >
              Open AI Assistant
            </Link>
          }
        />
      ) : (
        <div className="space-y-3">
          {conversations.map((conv) => (
            <Card key={conv.id} className="flex flex-wrap items-center justify-between gap-4 p-5">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    to={`/assistant?conversationId=${conv.id}`}
                    className="truncate text-sm font-semibold text-slate-900 hover:text-indigo-600"
                  >
                    {conv.title}
                  </Link>
                  <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium capitalize text-slate-600">
                    {conv.scope_type}
                  </span>
                  <span className="text-xs text-slate-400">
                    {conv.message_count} message{conv.message_count === 1 ? "" : "s"}
                  </span>
                </div>
                {conv.last_message_preview && (
                  <p className="mt-1 truncate text-xs text-slate-500">
                    {conv.last_message_preview}
                  </p>
                )}
                <p className="mt-1 text-[11px] text-slate-400">
                  Updated {formatDateTime(conv.updated_at)}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Link
                  to={`/assistant?conversationId=${conv.id}`}
                  className="rounded-xl bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100"
                >
                  Resume
                </Link>
                <button
                  type="button"
                  onClick={() => {
                    setRenameTarget(conv);
                    setRenameTitle(conv.title);
                  }}
                  className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-indigo-600"
                  title="Rename"
                >
                  <Edit3 className="h-4 w-4" />
                </button>
                <button
                  type="button"
                  onClick={() => void handleDelete(conv)}
                  className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-50 hover:text-rose-600"
                  title="Delete"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
            </Card>
          ))}
        </div>
      )}

      <Modal
        open={renameTarget !== null}
        title="Rename Conversation"
        onClose={() => setRenameTarget(null)}
      >
        <form onSubmit={(e) => void handleRename(e)} className="space-y-4">
          <input
            type="text"
            required
            value={renameTitle}
            onChange={(e) => setRenameTitle(e.target.value)}
            className="w-full rounded-xl border border-slate-200 px-3.5 py-2.5 text-sm"
          />
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setRenameTarget(null)}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
            >
              Save
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
