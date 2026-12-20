import { useCallback, useEffect, useState } from "react";
import {
  ArrowLeft,
  Bot,
  Download,
  Loader2,
  RefreshCw,
  Sparkles,
  Tag,
  Trash2,
} from "lucide-react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { categoriesApi, documentsApi } from "../api/endpoints";
import {
  Card,
  EmptyState,
  ErrorState,
  LoadingState,
  StatusBadge,
} from "../components/ui/Primitives";
import { useToast } from "../context/ToastContext";
import type {
  CategoryListResponse,
  DocumentChunk,
  DocumentItem,
  DocumentStatusResponse,
} from "../types/api";
import { extractApiError, formatBytes, formatDateTime, formatPageRange } from "../utils/format";

export function DocumentDetailsPage() {
  const { id } = useParams<{ id: string }>();
  const navigate = useNavigate();
  const { showToast } = useToast();

  const [doc, setDoc] = useState<DocumentItem | null>(null);
  const [statusInfo, setStatusInfo] = useState<DocumentStatusResponse | null>(null);
  const [chunks, setChunks] = useState<DocumentChunk[]>([]);
  const [categories, setCategories] = useState<CategoryListResponse | null>(null);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [summarizing, setSummarizing] = useState(false);
  const [categorizing, setCategorizing] = useState(false);
  const [summaryTab, setSummaryTab] = useState<"short" | "detailed" | "structured">("short");
  const [selectedCategory, setSelectedCategory] = useState("");

  const loadDetails = useCallback(async () => {
    if (!id) return;
    setError(null);
    try {
      const [docRes, statusRes, chunksRes, catsRes] = await Promise.all([
        documentsApi.get(id),
        documentsApi.getStatus(id),
        documentsApi.getChunks(id, 30, 0),
        categoriesApi.list(),
      ]);
      setDoc(docRes);
      setSelectedCategory(docRes.category || "");
      setStatusInfo(statusRes);
      setChunks(chunksRes.items);
      setCategories(catsRes);
    } catch (err) {
      setError(extractApiError(err, "Failed to load document details."));
    } finally {
      setLoading(false);
    }
  }, [id]);

  useEffect(() => {
    void loadDetails();
  }, [loadDetails]);

  useEffect(() => {
    if (
      !doc ||
      (doc.processing_status !== "pending" && doc.processing_status !== "processing")
    ) {
      return;
    }
    const targetId = doc.id;
    const timer = window.setInterval(() => {
      void documentsApi
        .getStatus(targetId)
        .then((nextStatus) => {
          setStatusInfo(nextStatus);
          if (
            nextStatus.processing_status === "completed" ||
            nextStatus.processing_status === "failed"
          ) {
            void loadDetails();
          }
        })
        .catch(() => {});
    }, 2500);
    return () => window.clearInterval(timer);
  }, [doc?.id, doc?.processing_status, loadDetails]);

  const handleSummarize = async () => {
    if (!doc) return;
    setSummarizing(true);
    try {
      await documentsApi.summarize(doc.id, "all");
      showToast("success", "Summaries generated");
      await loadDetails();
    } catch (err) {
      showToast("error", "Summarization failed", extractApiError(err));
    } finally {
      setSummarizing(false);
    }
  };

  const handleAutoCategorize = async () => {
    if (!doc) return;
    setCategorizing(true);
    try {
      const res = await documentsApi.categorize(doc.id);
      showToast("success", "Auto-categorized", `Assigned to ${res.category}`);
      await loadDetails();
    } catch (err) {
      showToast("error", "Categorization failed", extractApiError(err));
    } finally {
      setCategorizing(false);
    }
  };

  const handleManualCategoryChange = async (nextCategory: string) => {
    if (!doc) return;
    setSelectedCategory(nextCategory);
    try {
      await documentsApi.update(doc.id, { category: nextCategory });
      showToast("success", "Category updated", nextCategory);
      await loadDetails();
    } catch (err) {
      showToast("error", "Category update failed", extractApiError(err));
    }
  };

  const handleReprocess = async () => {
    if (!doc) return;
    try {
      await documentsApi.reprocess(doc.id);
      showToast("info", "Reprocessing queued");
      await loadDetails();
    } catch (err) {
      showToast("error", "Reprocess failed", extractApiError(err));
    }
  };

  const handleDelete = async () => {
    if (!doc) return;
    try {
      await documentsApi.remove(doc.id);
      showToast("success", "Document deleted");
      navigate("/documents");
    } catch (err) {
      showToast("error", "Delete failed", extractApiError(err));
    }
  };

  if (loading) return <LoadingState label="Loading document details..." />;
  if (error || !doc) {
    return <ErrorState message={error || "Document not found."} onRetry={() => void loadDetails()} />;
  }

  const allCategoryChoices = Array.from(
    new Set([
      ...(categories?.items.map((c) => c.name) ?? []),
      ...(categories?.default_categories ?? []),
      ...(doc.category ? [doc.category] : []),
    ])
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link
            to="/documents"
            className="mb-2 inline-flex items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-indigo-600"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            Back to My Documents
          </Link>
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-bold tracking-tight text-slate-900">{doc.title}</h1>
            <StatusBadge status={doc.processing_status} />
          </div>
          <p className="mt-1 text-xs text-slate-500">
            {doc.original_filename} · {doc.file_extension.toUpperCase()} ·{" "}
            {formatBytes(doc.file_size_bytes)} · Uploaded {formatDateTime(doc.created_at)}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={`/assistant?documentId=${doc.id}`}
            className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            <Bot className="h-4 w-4" />
            Chat with Document
          </Link>
          <button
            type="button"
            onClick={() => void documentsApi.download(doc.id, doc.original_filename)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Download className="h-4 w-4" />
            Download
          </button>
          <button
            type="button"
            onClick={() => void handleReprocess()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-4 w-4" />
            Reprocess
          </button>
          <button
            type="button"
            onClick={() => void handleDelete()}
            className="inline-flex items-center gap-1.5 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2 text-xs font-semibold text-rose-700 hover:bg-rose-100"
          >
            <Trash2 className="h-4 w-4" />
            Delete
          </button>
        </div>
      </div>

      {doc.processing_error && (
        <div className="rounded-2xl border border-rose-200 bg-rose-50 p-4 text-xs text-rose-800">
          <p className="font-semibold">Processing Error</p>
          <p className="mt-1">{doc.processing_error}</p>
        </div>
      )}

      {statusInfo?.latest_job &&
        (doc.processing_status === "pending" || doc.processing_status === "processing") && (
          <Card className="p-4">
            <div className="flex items-center justify-between text-xs font-medium text-slate-700">
              <span>
                Stage: <strong className="capitalize">{statusInfo.latest_job.current_stage || "queued"}</strong>
              </span>
              <span>{statusInfo.latest_job.progress_pct}%</span>
            </div>
            <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-100">
              <div
                className="h-full bg-indigo-600 transition-all"
                style={{ width: `${statusInfo.latest_job.progress_pct}%` }}
              />
            </div>
          </Card>
        )}

      <div className="grid gap-4 sm:grid-cols-4">
        <Card className="p-4">
          <p className="text-xs text-slate-500">Pages</p>
          <p className="mt-1 text-xl font-bold text-slate-900">{doc.page_count ?? "—"}</p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-slate-500">Words</p>
          <p className="mt-1 text-xl font-bold text-slate-900">
            {doc.word_count?.toLocaleString() ?? "—"}
          </p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-slate-500">Indexed Chunks</p>
          <p className="mt-1 text-xl font-bold text-slate-900">{doc.chunk_count}</p>
        </Card>
        <Card className="p-4">
          <p className="text-xs text-slate-500">Category</p>
          <p className="mt-1 text-xl font-bold text-slate-900">{doc.category || "None"}</p>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="p-6 lg:col-span-2">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-slate-900">AI Document Summaries</h2>
              <p className="text-xs text-slate-500">
                Short overview, detailed narrative, and structured insights
              </p>
            </div>
            <button
              type="button"
              disabled={summarizing || doc.processing_status !== "completed"}
              onClick={() => void handleSummarize()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              {summarizing ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <Sparkles className="h-3.5 w-3.5" />
              )}
              {doc.summary ? "Regenerate Summaries" : "Generate Summaries"}
            </button>
          </div>

          <div className="mb-4 flex gap-2 border-b border-slate-100 pb-2">
            {(["short", "detailed", "structured"] as const).map((tab) => (
              <button
                key={tab}
                type="button"
                onClick={() => setSummaryTab(tab)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold capitalize ${
                  summaryTab === tab
                    ? "bg-indigo-50 text-indigo-700"
                    : "text-slate-500 hover:bg-slate-50"
                }`}
              >
                {tab} Summary
              </button>
            ))}
          </div>

          {summaryTab === "short" &&
            (doc.summary ? (
              <p className="text-sm leading-relaxed text-slate-700">{doc.summary}</p>
            ) : (
              <EmptyState
                title="No summary generated yet"
                description="Click 'Generate Summaries' once indexing completes."
              />
            ))}

          {summaryTab === "detailed" &&
            (doc.detailed_summary ? (
              <p className="whitespace-pre-line text-sm leading-relaxed text-slate-700">
                {doc.detailed_summary}
              </p>
            ) : (
              <EmptyState
                title="No detailed summary yet"
                description="Generate summaries to produce a multi-paragraph breakdown."
              />
            ))}

          {summaryTab === "structured" &&
            (doc.structured_summary ? (
              <div className="space-y-4 text-sm text-slate-700">
                <div>
                  <p className="text-xs font-semibold uppercase text-slate-500">Executive Summary</p>
                  <p className="mt-1">{doc.structured_summary.executive_summary}</p>
                </div>
                {doc.structured_summary.key_points.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold uppercase text-slate-500">Key Points</p>
                    <ul className="mt-1 list-disc space-y-1 pl-5">
                      {doc.structured_summary.key_points.map((pt, i) => (
                        <li key={i}>{pt}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {doc.structured_summary.action_items.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold uppercase text-slate-500">Action Items</p>
                    <ul className="mt-1 list-disc space-y-1 pl-5">
                      {doc.structured_summary.action_items.map((item, i) => (
                        <li key={i}>{item}</li>
                      ))}
                    </ul>
                  </div>
                )}
                <div className="flex flex-wrap gap-2 pt-1">
                  {doc.structured_summary.topics.map((t) => (
                    <span
                      key={t}
                      className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700"
                    >
                      {t}
                    </span>
                  ))}
                  {doc.structured_summary.entities.map((ent) => (
                    <span
                      key={ent}
                      className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-medium text-slate-700"
                    >
                      {ent}
                    </span>
                  ))}
                </div>
              </div>
            ) : (
              <EmptyState
                title="No structured summary yet"
                description="Generate summaries to extract key points, entities, and action items."
              />
            ))}
        </Card>

        <Card className="space-y-4 p-6">
          <div className="flex items-center justify-between">
            <h2 className="text-base font-semibold text-slate-900">Categorization & Tags</h2>
            <button
              type="button"
              disabled={categorizing || doc.processing_status !== "completed"}
              onClick={() => void handleAutoCategorize()}
              className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
            >
              {categorizing ? (
                <Loader2 className="h-3 w-3 animate-spin" />
              ) : (
                <Tag className="h-3 w-3" />
              )}
              Auto-Categorize
            </button>
          </div>

          <div>
            <label htmlFor="doc-category-select" className="block text-xs font-medium text-slate-600">
              Assigned Category {doc.category_source ? `(${doc.category_source})` : ""}
            </label>
            <select
              id="doc-category-select"
              value={selectedCategory}
              onChange={(e) => void handleManualCategoryChange(e.target.value)}
              className="mt-1.5 w-full rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-800"
            >
              <option value="">Uncategorized</option>
              {allCategoryChoices.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </div>

          <div>
            <p className="text-xs font-medium text-slate-600">Tags</p>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {doc.tags.length === 0 ? (
                <span className="text-xs text-slate-400">No tags yet</span>
              ) : (
                doc.tags.map((tag) => (
                  <span
                    key={tag}
                    className="rounded-lg bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-700"
                  >
                    #{tag}
                  </span>
                ))
              )}
            </div>
          </div>

          <div className="border-t border-slate-100 pt-3 text-[11px] text-slate-400">
            <p className="truncate">SHA-256: {doc.sha256_checksum}</p>
          </div>
        </Card>
      </div>

      <Card className="p-6">
        <h2 className="mb-1 text-base font-semibold text-slate-900">
          Extracted Chunks ({chunks.length})
        </h2>
        <p className="mb-4 text-xs text-slate-500">
          Cleaned text segments with preserved page numbers and token counts
        </p>
        {chunks.length === 0 ? (
          <EmptyState
            title="No chunks available"
            description="Chunks will appear here once extraction finishes."
          />
        ) : (
          <div className="space-y-3">
            {chunks.map((chunk) => (
              <div
                key={chunk.id}
                className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 text-xs"
              >
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-slate-500">
                  <span className="font-semibold text-slate-700">
                    Chunk #{chunk.chunk_index + 1} · {formatPageRange(chunk.page_number, chunk.page_end)}
                    {chunk.section_title ? ` · ${chunk.section_title}` : ""}
                  </span>
                  <span>{chunk.token_count} tokens</span>
                </div>
                <p className="whitespace-pre-wrap leading-relaxed text-slate-700">{chunk.content}</p>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}
