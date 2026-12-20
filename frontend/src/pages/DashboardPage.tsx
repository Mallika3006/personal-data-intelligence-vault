import { useCallback, useEffect, useState } from "react";
import {
  ArrowRight,
  Bot,
  Database,
  FileText,
  FolderKanban,
  HardDrive,
  MessageSquare,
  Search,
} from "lucide-react";
import { Link } from "react-router-dom";
import { analyticsApi, collectionsApi, documentsApi } from "../api/endpoints";
import { DocumentUploadBox } from "../components/documents/DocumentUploadBox";
import { Card, EmptyState, ErrorState, LoadingState, StatusBadge } from "../components/ui/Primitives";
import type { AnalyticsOverview, CollectionItem, DocumentItem } from "../types/api";
import { extractApiError, formatBytes, formatDateTime } from "../utils/format";

export function DashboardPage() {
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [recentDocs, setRecentDocs] = useState<DocumentItem[]>([]);
  const [collections, setCollections] = useState<CollectionItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    setError(null);
    try {
      const [ov, docsRes, colsRes] = await Promise.all([
        analyticsApi.overview(),
        documentsApi.list({ limit: 6, sort_by: "created_at", sort_order: "desc" }),
        collectionsApi.list(50, 0),
      ]);
      setOverview(ov);
      setRecentDocs(docsRes.items);
      setCollections(colsRes.items);
    } catch (err) {
      setError(extractApiError(err, "Failed to load dashboard metrics."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadDashboard();
  }, [loadDashboard]);

  // Poll automatically while any recent document is pending or processing.
  useEffect(() => {
    const hasActive = recentDocs.some(
      (d) => d.processing_status === "pending" || d.processing_status === "processing"
    );
    if (!hasActive) return;
    const timer = window.setInterval(() => {
      void loadDashboard();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [recentDocs, loadDashboard]);

  if (loading) return <LoadingState label="Loading vault overview..." />;
  if (error || !overview) {
    return <ErrorState message={error || "Overview unavailable."} onRetry={() => void loadDashboard()} />;
  }

  const kpis = [
    {
      label: "Documents",
      value: overview.total_documents.toLocaleString(),
      sub: `${overview.completed_documents} indexed · ${overview.processing_documents} active`,
      icon: FileText,
      color: "bg-indigo-50 text-indigo-600",
    },
    {
      label: "Storage Used",
      value: formatBytes(overview.total_storage_bytes),
      sub: `${overview.total_words.toLocaleString()} extracted words`,
      icon: HardDrive,
      color: "bg-emerald-50 text-emerald-600",
    },
    {
      label: "Vector Chunks",
      value: overview.total_chunks.toLocaleString(),
      sub: `${overview.total_collections} collections`,
      icon: Database,
      color: "bg-sky-50 text-sky-600",
    },
    {
      label: "AI Queries",
      value: overview.total_ai_queries.toLocaleString(),
      sub: `${overview.total_conversations} conversations`,
      icon: MessageSquare,
      color: "bg-violet-50 text-violet-600",
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Vault Dashboard</h1>
          <p className="text-sm text-slate-500">
            Live telemetry across your documents, pgvector chunks, and AI conversations.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Link
            to="/search"
            className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            <Search className="h-4 w-4" />
            Smart Search
          </Link>
          <Link
            to="/assistant"
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            <Bot className="h-4 w-4" />
            Open AI Assistant
          </Link>
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((kpi) => {
          const Icon = kpi.icon;
          return (
            <Card key={kpi.label} className="p-5">
              <div className="flex items-start justify-between">
                <div>
                  <p className="text-xs font-medium text-slate-500">{kpi.label}</p>
                  <p className="mt-1.5 text-2xl font-bold text-slate-900">{kpi.value}</p>
                  <p className="mt-1 text-xs text-slate-500">{kpi.sub}</p>
                </div>
                <div className={`rounded-xl p-2.5 ${kpi.color}`}>
                  <Icon className="h-5 w-5" />
                </div>
              </div>
            </Card>
          );
        })}
      </div>

      <div className="grid gap-6 lg:grid-cols-5">
        <Card className="p-6 lg:col-span-2">
          <h2 className="mb-1 text-base font-semibold text-slate-900">Quick Upload</h2>
          <p className="mb-4 text-xs text-slate-500">
            Ingest PDF, DOCX, TXT, or Markdown directly into your knowledge base.
          </p>
          <DocumentUploadBox
            compact
            collections={collections}
            onUploaded={() => void loadDashboard()}
          />
          <div className="mt-5 flex items-center justify-between border-t border-slate-100 pt-4 text-xs">
            <Link
              to="/collections"
              className="inline-flex items-center gap-1.5 font-medium text-slate-600 hover:text-indigo-600"
            >
              <FolderKanban className="h-4 w-4" />
              Manage Collections ({overview.total_collections})
            </Link>
            <Link
              to="/analytics"
              className="inline-flex items-center gap-1 font-semibold text-indigo-600 hover:text-indigo-700"
            >
              Full Analytics
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </Card>

        <Card className="p-6 lg:col-span-3">
          <div className="mb-4 flex items-center justify-between">
            <div>
              <h2 className="text-base font-semibold text-slate-900">Recent Documents</h2>
              <p className="text-xs text-slate-500">Latest uploads and indexing status</p>
            </div>
            <Link
              to="/documents"
              className="inline-flex items-center gap-1 text-xs font-semibold text-indigo-600 hover:text-indigo-700"
            >
              View All
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>

          {recentDocs.length === 0 ? (
            <EmptyState
              title="No documents uploaded yet"
              description="Upload your first PDF, DOCX, TXT, or Markdown file to start searching and chatting."
            />
          ) : (
            <div className="divide-y divide-slate-100">
              {recentDocs.map((doc) => (
                <div key={doc.id} className="flex items-center justify-between gap-3 py-3">
                  <div className="min-w-0">
                    <Link
                      to={`/documents/${doc.id}`}
                      className="block truncate text-sm font-semibold text-slate-900 hover:text-indigo-600"
                    >
                      {doc.title}
                    </Link>
                    <p className="mt-0.5 text-xs text-slate-500">
                      {doc.file_extension.toUpperCase()} · {formatBytes(doc.file_size_bytes)} ·{" "}
                      {formatDateTime(doc.created_at)}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {doc.category && (
                      <span className="hidden rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700 sm:inline-block">
                        {doc.category}
                      </span>
                    )}
                    <StatusBadge status={doc.processing_status} />
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}
