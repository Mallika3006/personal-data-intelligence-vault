import React, { useEffect, useState } from "react";
import { Loader2, Search, Sparkles } from "lucide-react";
import { Link } from "react-router-dom";
import { categoriesApi, collectionsApi, searchApi } from "../api/endpoints";
import { Card, EmptyState, ErrorState } from "../components/ui/Primitives";
import { useAuth } from "../context/AuthContext";
import type {
  CategoryListResponse,
  CollectionItem,
  SearchMode,
  SearchResultItem,
} from "../types/api";
import { extractApiError, formatPageRange } from "../utils/format";

function highlightTerms(text: string, query: string) {
  const terms = Array.from(
    new Set(
      query
        .toLowerCase()
        .split(/\s+/)
        .map((t) => t.replace(/[^a-z0-9_-]/g, ""))
        .filter((t) => t.length >= 3)
    )
  );
  if (terms.length === 0) return text;
  const escaped = terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const regex = new RegExp(`(${escaped.join("|")})`, "gi");
  const exactRegex = new RegExp(`^(?:${escaped.join("|")})$`, "i");
  const parts = text.split(regex);
  return parts.map((part, idx) =>
    exactRegex.test(part) ? (
      <mark key={idx} className="rounded bg-amber-100 px-0.5 font-semibold text-amber-950">
        {part}
      </mark>
    ) : (
      part
    )
  );
}

export function SearchPage() {
  const { user } = useAuth();
  const preferredMode = (user?.preferences?.default_search_mode as SearchMode) || "hybrid";
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<SearchMode>(preferredMode);
  const [topK, setTopK] = useState(10);
  const [collectionId, setCollectionId] = useState("");
  const [category, setCategory] = useState("");
  const [fileExt, setFileExt] = useState("");

  const [collections, setCollections] = useState<CollectionItem[]>([]);
  const [categories, setCategories] = useState<CategoryListResponse | null>(null);

  const [results, setResults] = useState<SearchResultItem[]>([]);
  const [hasSearched, setHasSearched] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void Promise.all([collectionsApi.list(100, 0), categoriesApi.list()])
      .then(([cols, cats]) => {
        setCollections(cols.items);
        setCategories(cats);
      })
      .catch(() => {});
  }, []);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!query.trim()) return;
    setLoading(true);
    setError(null);
    setHasSearched(true);
    try {
      const res = await searchApi.search({
        query: query.trim(),
        mode,
        top_k: topK,
        collection_id: collectionId || null,
        category: category || null,
        file_extension: fileExt || null,
      });
      setResults(res.results);
    } catch (err) {
      setError(extractApiError(err, "Search failed."));
    } finally {
      setLoading(false);
    }
  };

  const categoryChoices = Array.from(
    new Set([
      ...(categories?.items.map((c) => c.name) ?? []),
      ...(categories?.default_categories ?? []),
    ])
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">Smart Search</h1>
        <p className="text-sm text-slate-500">
          Combine pgvector semantic similarity and PostgreSQL full-text ranking across your vault.
        </p>
      </div>

      <Card className="p-5">
        <form onSubmit={(e) => void handleSearch(e)} className="space-y-4">
          <div className="flex flex-col gap-3 sm:flex-row">
            <div className="relative flex-1">
              <Search className="pointer-events-none absolute top-3 left-3.5 h-4 w-4 text-slate-400" />
              <input
                type="text"
                required
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Ask a conceptual question or enter exact keywords, error codes, clauses..."
                className="w-full rounded-xl border border-slate-200 py-2.5 pr-4 pl-10 text-sm focus:border-indigo-500 focus:outline-none"
              />
            </div>
            <button
              type="submit"
              disabled={loading}
              className="inline-flex items-center justify-center gap-2 rounded-xl bg-indigo-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}
              Search
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
            <select
              aria-label="Search mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as SearchMode)}
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-medium text-slate-700"
            >
              <option value="hybrid">Hybrid (Vector + Keyword RRF)</option>
              <option value="semantic">Semantic (pgvector)</option>
              <option value="keyword">Keyword (Full-Text)</option>
            </select>

            <select
              aria-label="Filter collection"
              value={collectionId}
              onChange={(e) => setCollectionId(e.target.value)}
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-700"
            >
              <option value="">All Collections</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter category"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-700"
            >
              <option value="">All Categories</option>
              {categoryChoices.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter file type"
              value={fileExt}
              onChange={(e) => setFileExt(e.target.value)}
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-700"
            >
              <option value="">All File Types</option>
              <option value="pdf">PDF</option>
              <option value="docx">DOCX</option>
              <option value="txt">TXT</option>
              <option value="md">Markdown</option>
            </select>

            <select
              aria-label="Result limit"
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
              className="rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-700"
            >
              <option value={5}>Top 5 results</option>
              <option value={10}>Top 10 results</option>
              <option value={20}>Top 20 results</option>
            </select>
          </div>
        </form>
      </Card>

      {error ? (
        <ErrorState message={error} />
      ) : !hasSearched ? (
        <EmptyState
          title="Search your indexed documents"
          description="Use Hybrid mode to match both semantic concepts and exact terms or identifiers."
        />
      ) : results.length === 0 ? (
        <EmptyState
          title="No matching snippets found"
          description="Try broadening your query or adjusting collection and category filters."
        />
      ) : (
        <div className="space-y-3">
          <p className="text-xs font-medium text-slate-500">
            Found {results.length} relevant snippet{results.length === 1 ? "" : "s"} ({mode} mode)
          </p>
          {results.map((item) => (
            <Card key={item.chunk_id} className="p-5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    to={`/documents/${item.document_id}`}
                    className="text-sm font-semibold text-indigo-700 hover:underline"
                  >
                    {item.document_title}
                  </Link>
                  <span className="rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium uppercase text-slate-600">
                    {item.file_extension}
                  </span>
                  <span className="text-xs text-slate-500">
                    {formatPageRange(item.page_number, item.page_end)}
                    {item.section_title ? ` · ${item.section_title}` : ""}
                  </span>
                </div>
                <div className="flex items-center gap-2 text-[11px] font-medium text-slate-600">
                  <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-indigo-700">
                    Score {(item.similarity_score * 100).toFixed(1)}%
                  </span>
                  {item.vector_score !== null && (
                    <span>Vec {item.vector_score.toFixed(2)}</span>
                  )}
                  {item.keyword_score !== null && (
                    <span>KW {item.keyword_score.toFixed(2)}</span>
                  )}
                </div>
              </div>
              <p className="mt-2.5 text-sm leading-relaxed text-slate-700">
                {highlightTerms(item.snippet, query)}
              </p>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
