import { useCallback, useEffect, useState } from "react";
import { BarChart3, BookOpen, CheckCircle2, Database, FileText, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { analyticsApi } from "../api/endpoints";
import { Card, EmptyState, ErrorState, LoadingState } from "../components/ui/Primitives";
import type { AnalyticsActivity, AnalyticsOverview, TopCitedDocument } from "../types/api";
import { extractApiError, formatBytes, formatShortDate } from "../utils/format";

const CHART_COLORS = ["#4f46e5", "#0ea5e9", "#10b981", "#f59e0b", "#ec4899", "#8b5cf6"];

export function AnalyticsPage() {
  const [days, setDays] = useState<7 | 30 | 90>(30);
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [activity, setActivity] = useState<AnalyticsActivity | null>(null);
  const [topDocs, setTopDocs] = useState<TopCitedDocument[]>([]);
  const [loading, setLoading] = useState(true);
  const [activityLoading, setActivityLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAnalytics = useCallback(async (selectedDays: 7 | 30 | 90) => {
    setLoading(true);
    setError(null);
    try {
      const [ov, act, top] = await Promise.all([
        analyticsApi.overview(),
        analyticsApi.activity(selectedDays),
        analyticsApi.topDocuments(10),
      ]);
      setOverview(ov);
      setActivity(act);
      setTopDocs(top.items);
    } catch (err) {
      setError(extractApiError(err, "Failed to load analytics"));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAnalytics(days);
    // Initial mount loads with default days; period toggles use handleDaysChange
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loadAnalytics]);

  const handleDaysChange = async (nextDays: 7 | 30 | 90) => {
    setDays(nextDays);
    setActivityLoading(true);
    try {
      const act = await analyticsApi.activity(nextDays);
      setActivity(act);
    } catch (err) {
      setError(extractApiError(err, "Failed to update activity window"));
    } finally {
      setActivityLoading(false);
    }
  };

  if (loading) return <LoadingState label="Computing vault analytics..." />;
  if (error || !overview || !activity) {
    return (
      <ErrorState
        message={error || "Analytics unavailable"}
        onRetry={() => void loadAnalytics(days)}
      />
    );
  }

  const activityData = activity.series.map((pt) => ({
    ...pt,
    label: formatShortDate(pt.date),
  }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-slate-900">Vault Analytics</h1>
          <p className="mt-1 text-sm text-slate-500">
            Live database metrics for ingestion volume, vector indexing, AI queries, and citations.
          </p>
        </div>
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1">
          {([7, 30, 90] as const).map((option) => (
            <button
              key={option}
              type="button"
              onClick={() => void handleDaysChange(option)}
              disabled={activityLoading}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                days === option
                  ? "bg-indigo-600 text-white"
                  : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              Last {option}d
            </button>
          ))}
        </div>
      </div>

      {/* KPI cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="p-5">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Documents
            </p>
            <FileText className="h-4 w-4 text-indigo-600" />
          </div>
          <p className="mt-2 text-2xl font-bold text-slate-900">{overview.total_documents}</p>
          <p className="mt-1 text-xs text-slate-500">
            {overview.completed_documents} ready · {overview.failed_documents} failed
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Vector Chunks
            </p>
            <Database className="h-4 w-4 text-sky-600" />
          </div>
          <p className="mt-2 text-2xl font-bold text-slate-900">
            {overview.total_chunks.toLocaleString()}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {overview.total_words.toLocaleString()} extracted words
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              AI Queries
            </p>
            <Sparkles className="h-4 w-4 text-emerald-600" />
          </div>
          <p className="mt-2 text-2xl font-bold text-slate-900">{overview.total_ai_queries}</p>
          <p className="mt-1 text-xs text-slate-500">
            Across {overview.total_conversations} conversations
          </p>
        </Card>

        <Card className="p-5">
          <div className="flex items-center justify-between">
            <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Storage & Collections
            </p>
            <CheckCircle2 className="h-4 w-4 text-amber-600" />
          </div>
          <p className="mt-2 text-2xl font-bold text-slate-900">
            {formatBytes(overview.total_storage_bytes)}
          </p>
          <p className="mt-1 text-xs text-slate-500">
            {overview.total_collections} collections organized
          </p>
        </Card>
      </div>

      {/* Activity timeline */}
      <Card className="p-5">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              Uploads & AI Query Activity ({days} Days)
            </h2>
            <p className="text-xs text-slate-500">
              Daily trend across uploaded documents, assistant turns, and failed jobs
            </p>
          </div>
          {activityLoading && <span className="text-xs text-indigo-600">Updating...</span>}
        </div>
        <div className="h-72 w-full">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={activityData} margin={{ top: 10, right: 12, left: -16, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
              <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#64748b" }} />
              <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#64748b" }} />
              <Tooltip />
              <Area
                type="monotone"
                dataKey="uploads"
                name="Uploads"
                stroke="#4f46e5"
                fill="#c7d2fe"
                strokeWidth={2}
              />
              <Area
                type="monotone"
                dataKey="ai_queries"
                name="AI Queries"
                stroke="#10b981"
                fill="#a7f3d0"
                strokeWidth={2}
              />
              <Area
                type="monotone"
                dataKey="failed_jobs"
                name="Failed Jobs"
                stroke="#f43f5e"
                fill="#fecdd3"
                strokeWidth={2}
              />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      </Card>

      {/* Breakdowns */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-5">
          <div className="mb-4 flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-indigo-600" />
            <h2 className="text-base font-semibold text-slate-900">Documents by Category</h2>
          </div>
          {overview.category_breakdown.length === 0 ? (
            <EmptyState
              title="No categorized documents yet"
              description="Upload and process documents to see category distribution."
            />
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={overview.category_breakdown}
                  margin={{ top: 8, right: 12, left: -16, bottom: 16 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="label" tick={{ fontSize: 11, fill: "#64748b" }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#64748b" }} />
                  <Tooltip />
                  <Bar dataKey="count" name="Documents" radius={[6, 6, 0, 0]}>
                    {overview.category_breakdown.map((entry, idx) => (
                      <Cell key={entry.label} fill={CHART_COLORS[idx % CHART_COLORS.length]} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <Card className="p-5">
          <div className="mb-4 flex items-center gap-2">
            <BookOpen className="h-4 w-4 text-sky-600" />
            <h2 className="text-base font-semibold text-slate-900">Formats & Processing Status</h2>
          </div>
          {overview.extension_breakdown.length === 0 && overview.status_breakdown.length === 0 ? (
            <EmptyState
              title="No format statistics yet"
              description="File extensions and processing states appear here once you add documents."
            />
          ) : (
            <div className="space-y-5">
              <div>
                <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  File Extensions
                </p>
                <div className="space-y-2">
                  {overview.extension_breakdown.map((item) => {
                    const pct = overview.total_documents
                      ? Math.round((item.count / overview.total_documents) * 100)
                      : 0;
                    return (
                      <div key={item.label}>
                        <div className="mb-1 flex justify-between text-xs font-medium text-slate-700">
                          <span className="uppercase">{item.label}</span>
                          <span>
                            {item.count} ({pct}%)
                          </span>
                        </div>
                        <div className="h-2 overflow-hidden rounded-full bg-slate-100">
                          <div
                            className="h-full rounded-full bg-indigo-600"
                            style={{ width: `${pct}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>

              <div>
                <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Processing Status
                </p>
                <div className="flex flex-wrap gap-2">
                  {overview.status_breakdown.map((st) => (
                    <span
                      key={st.label}
                      className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 capitalize"
                    >
                      {st.label}: <span className="font-bold text-slate-900">{st.count}</span>
                    </span>
                  ))}
                </div>
              </div>
            </div>
          )}
        </Card>
      </div>

      {/* Top cited documents */}
      <Card className="p-5">
        <div className="mb-4">
          <h2 className="text-base font-semibold text-slate-900">Most Cited Documents</h2>
          <p className="text-xs text-slate-500">
            Documents referenced most frequently as grounded RAG citations
          </p>
        </div>
        {topDocs.length === 0 ? (
          <EmptyState
            title="No citations recorded yet"
            description="Ask questions in the AI Assistant to track which documents provide answers most often."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="border-b border-slate-200 text-xs uppercase text-slate-500">
                  <th className="py-2 pr-4 font-semibold">Document</th>
                  <th className="py-2 pr-4 font-semibold">Format</th>
                  <th className="py-2 pr-4 font-semibold">Category</th>
                  <th className="py-2 text-right font-semibold">Citations</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {topDocs.map((doc) => (
                  <tr key={doc.document_id} className="hover:bg-slate-50">
                    <td className="py-3 pr-4">
                      <Link
                        to={`/documents/${doc.document_id}`}
                        className="font-medium text-indigo-600 hover:underline"
                      >
                        {doc.document_title}
                      </Link>
                    </td>
                    <td className="py-3 pr-4 uppercase text-xs font-semibold text-slate-600">
                      {doc.file_extension}
                    </td>
                    <td className="py-3 pr-4 text-xs text-slate-600">
                      {doc.category || "Uncategorized"}
                    </td>
                    <td className="py-3 text-right font-semibold text-slate-900">
                      {doc.citation_count}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
