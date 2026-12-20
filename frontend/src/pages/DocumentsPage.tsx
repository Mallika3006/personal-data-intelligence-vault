import React, { useCallback, useEffect, useState } from "react";
import {
  Download,
  Edit3,
  Eye,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";
import { Link } from "react-router-dom";
import { categoriesApi, collectionsApi, documentsApi } from "../api/endpoints";
import { DocumentUploadBox } from "../components/documents/DocumentUploadBox";
import {
  Card,
  EmptyState,
  ErrorState,
  LoadingState,
  Modal,
  StatusBadge,
} from "../components/ui/Primitives";
import { useToast } from "../context/ToastContext";
import type { CategoryListResponse, CollectionItem, DocumentItem } from "../types/api";
import { extractApiError, formatBytes, formatDateTime } from "../utils/format";

export function DocumentsPage() {
  const { showToast } = useToast();
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [total, setTotal] = useState(0);
  const [collections, setCollections] = useState<CollectionItem[]>([]);
  const [categories, setCategories] = useState<CategoryListResponse | null>(null);

  const [query, setQuery] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [extFilter, setExtFilter] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [collectionFilter, setCollectionFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const limit = 15;

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [renameDoc, setRenameDoc] = useState<DocumentItem | null>(null);
  const [renameTitle, setRenameTitle] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<DocumentItem | null>(null);

  const fetchDocuments = useCallback(async () => {
    setError(null);
    try {
      const res = await documentsApi.list({
        q: query.trim() || undefined,
        status: statusFilter || undefined,
        file_extension: extFilter || undefined,
        category: categoryFilter || undefined,
        collection_id: collectionFilter || undefined,
        limit,
        offset,
      });
      setDocs(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(extractApiError(err, "Failed to load documents."));
    } finally {
      setLoading(false);
    }
  }, [query, statusFilter, extFilter, categoryFilter, collectionFilter, offset]);

  useEffect(() => {
    void fetchDocuments();
  }, [fetchDocuments]);

  useEffect(() => {
    void Promise.all([collectionsApi.list(100, 0), categoriesApi.list()])
      .then(([cols, cats]) => {
        setCollections(cols.items);
        setCategories(cats);
      })
      .catch(() => {
        // Non-critical filter dropdown metadata
      });
  }, []);

  useEffect(() => {
    const active = docs.some(
      (d) => d.processing_status === "pending" || d.processing_status === "processing"
    );
    if (!active) return;
    const timer = window.setInterval(() => {
      void fetchDocuments();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [docs, fetchDocuments]);

  const handleRenameSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!renameDoc) return;
    try {
      await documentsApi.update(renameDoc.id, { title: renameTitle });
      showToast("success", "Document renamed");
      setRenameDoc(null);
      void fetchDocuments();
    } catch (err) {
      showToast("error", "Rename failed", extractApiError(err));
    }
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    try {
      await documentsApi.remove(deleteTarget.id);
      showToast("success", "Document deleted", deleteTarget.title);
      setDeleteTarget(null);
      void fetchDocuments();
    } catch (err) {
      showToast("error", "Delete failed", extractApiError(err));
    }
  };

  const handleReprocess = async (doc: DocumentItem) => {
    try {
      await documentsApi.reprocess(doc.id);
      showToast("info", "Reprocessing queued", doc.title);
      void fetchDocuments();
    } catch (err) {
      showToast("error", "Reprocess failed", extractApiError(err));
    }
  };

  const handleDownload = async (doc: DocumentItem) => {
    try {
      await documentsApi.download(doc.id, doc.original_filename);
    } catch (err) {
      showToast("error", "Download failed", extractApiError(err));
    }
  };

  const categoryOptions = Array.from(
    new Set([
      ...(categories?.items.map((c) => c.name) ?? []),
      ...(categories?.default_categories ?? []),
    ])
  );

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-slate-900">My Documents</h1>
        <p className="text-sm text-slate-500">
          Upload, organize, inspect, download, and manage your private knowledge base.
        </p>
      </div>

      <Card className="p-5">
        <DocumentUploadBox
          collections={collections}
          onUploaded={() => {
            setOffset(0);
            void fetchDocuments();
          }}
        />
      </Card>

      <Card className="p-4">
        <div className="grid gap-3 md:grid-cols-5">
          <div className="relative md:col-span-2">
            <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
            <input
              type="text"
              value={query}
              onChange={(e) => {
                setOffset(0);
                setQuery(e.target.value);
              }}
              placeholder="Filter by title or filename..."
              className="w-full rounded-xl border border-slate-200 py-2 pr-3 pl-9 text-xs focus:border-indigo-500 focus:outline-none"
            />
          </div>

          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              setOffset(0);
              setStatusFilter(e.target.value);
            }}
            className="rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-700"
          >
            <option value="">All Statuses</option>
            <option value="completed">Completed</option>
            <option value="processing">Processing</option>
            <option value="pending">Pending</option>
            <option value="failed">Failed</option>
          </select>

          <select
            aria-label="Filter by file type"
            value={extFilter}
            onChange={(e) => {
              setOffset(0);
              setExtFilter(e.target.value);
            }}
            className="rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-700"
          >
            <option value="">All Types</option>
            <option value="pdf">PDF</option>
            <option value="docx">DOCX</option>
            <option value="txt">TXT</option>
            <option value="md">Markdown</option>
          </select>

          <select
            aria-label="Filter by category"
            value={categoryFilter}
            onChange={(e) => {
              setOffset(0);
              setCategoryFilter(e.target.value);
            }}
            className="rounded-xl border border-slate-200 px-3 py-2 text-xs text-slate-700"
          >
            <option value="">All Categories</option>
            {categoryOptions.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </div>

        {collections.length > 0 && (
          <div className="mt-3 flex items-center gap-2">
            <label htmlFor="doc-filter-collection" className="text-xs font-medium text-slate-600">
              Collection:
            </label>
            <select
              id="doc-filter-collection"
              value={collectionFilter}
              onChange={(e) => {
                setOffset(0);
                setCollectionFilter(e.target.value);
              }}
              className="rounded-xl border border-slate-200 px-3 py-1.5 text-xs text-slate-700"
            >
              <option value="">All Collections</option>
              {collections.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
        )}
      </Card>

      {loading ? (
        <LoadingState label="Loading documents..." />
      ) : error ? (
        <ErrorState message={error} onRetry={() => void fetchDocuments()} />
      ) : docs.length === 0 ? (
        <EmptyState
          title="No documents found"
          description="Try clearing filters or upload documents above."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs font-semibold text-slate-600">
                <tr>
                  <th className="px-4 py-3">Document</th>
                  <th className="px-4 py-3">Type</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">Chunks</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3">Uploaded</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {docs.map((doc) => (
                  <tr key={doc.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <Link
                        to={`/documents/${doc.id}`}
                        className="font-semibold text-slate-900 hover:text-indigo-600"
                      >
                        {doc.title}
                      </Link>
                      <p className="text-xs text-slate-500">
                        {doc.original_filename} · {formatBytes(doc.file_size_bytes)}
                      </p>
                    </td>
                    <td className="px-4 py-3 text-xs font-medium uppercase text-slate-600">
                      {doc.file_extension}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">
                      {doc.category || "Uncategorized"}
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-600">{doc.chunk_count}</td>
                    <td className="px-4 py-3">
                      <StatusBadge status={doc.processing_status} />
                    </td>
                    <td className="px-4 py-3 text-xs text-slate-500">
                      {formatDateTime(doc.created_at)}
                    </td>
                    <td className="px-4 py-3">
                      <div className="flex items-center justify-end gap-1">
                        <Link
                          to={`/documents/${doc.id}`}
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-indigo-600"
                          title="View Details"
                        >
                          <Eye className="h-4 w-4" />
                        </Link>
                        <button
                          type="button"
                          onClick={() => void handleDownload(doc)}
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-indigo-600"
                          title="Download"
                        >
                          <Download className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setRenameDoc(doc);
                            setRenameTitle(doc.title);
                          }}
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-indigo-600"
                          title="Rename"
                        >
                          <Edit3 className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => void handleReprocess(doc)}
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-indigo-600"
                          title="Reprocess"
                        >
                          <RefreshCw className="h-4 w-4" />
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(doc)}
                          className="rounded-lg p-1.5 text-slate-500 hover:bg-rose-50 hover:text-rose-600"
                          title="Delete"
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between border-t border-slate-200 px-4 py-3 text-xs text-slate-600">
            <span>
              Showing {offset + 1}–{Math.min(offset + limit, total)} of {total}
            </span>
            <div className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset((p) => Math.max(0, p - limit))}
                className="rounded-lg border border-slate-200 px-3 py-1 font-medium disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={offset + limit >= total}
                onClick={() => setOffset((p) => p + limit)}
                className="rounded-lg border border-slate-200 px-3 py-1 font-medium disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        </Card>
      )}

      <Modal open={renameDoc !== null} title="Rename Document" onClose={() => setRenameDoc(null)}>
        <form onSubmit={(e) => void handleRenameSubmit(e)} className="space-y-4">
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
              onClick={() => setRenameDoc(null)}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
            >
              Save Title
            </button>
          </div>
        </form>
      </Modal>

      <Modal
        open={deleteTarget !== null}
        title="Delete Document"
        onClose={() => setDeleteTarget(null)}
      >
        <p className="text-sm text-slate-600">
          Are you sure you want to permanently delete{" "}
          <span className="font-semibold text-slate-900">{deleteTarget?.title}</span> and all of
          its indexed chunks?
        </p>
        <div className="mt-5 flex justify-end gap-2">
          <button
            type="button"
            onClick={() => setDeleteTarget(null)}
            className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={() => void handleDelete()}
            className="rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-700"
          >
            Delete Permanently
          </button>
        </div>
      </Modal>
    </div>
  );
}
