import React, { useCallback, useEffect, useRef, useState } from "react";
import { Bot, FolderPlus, Pencil, Plus, Trash2, X } from "lucide-react";
import { Link } from "react-router-dom";
import { collectionsApi, documentsApi } from "../api/endpoints";
import {
  Card,
  EmptyState,
  ErrorState,
  LoadingState,
  Modal,
  StatusBadge,
} from "../components/ui/Primitives";
import { useToast } from "../context/ToastContext";
import type { CollectionDetail, CollectionItem, DocumentItem } from "../types/api";
import { extractApiError, formatBytes } from "../utils/format";

export function CollectionsPage() {
  const { showToast } = useToast();
  const [collections, setCollections] = useState<CollectionItem[]>([]);
  const [selectedDetail, setSelectedDetail] = useState<CollectionDetail | null>(null);
  const [allDocs, setAllDocs] = useState<DocumentItem[]>([]);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [createOpen, setCreateOpen] = useState(false);
  const [newName, setNewName] = useState("");
  const [newDescription, setNewDescription] = useState("");
  const [newColor, setNewColor] = useState("#4F46E5");

  const [addDocOpen, setAddDocOpen] = useState(false);
  const [docToAdd, setDocToAdd] = useState("");
  const [editOpen, setEditOpen] = useState(false);
  const [editName, setEditName] = useState("");
  const [editDescription, setEditDescription] = useState("");
  const [editColor, setEditColor] = useState("#4F46E5");
  const selectedIdRef = useRef<string | null>(null);

  useEffect(() => {
    selectedIdRef.current = selectedDetail?.id ?? null;
  }, [selectedDetail?.id]);

  const loadCollections = useCallback(async () => {
    setError(null);
    try {
      const [colRes, docsRes] = await Promise.all([
        collectionsApi.list(100, 0),
        documentsApi.list({ limit: 100 }),
      ]);
      setCollections(colRes.items);
      setAllDocs(docsRes.items);
      const targetId = selectedIdRef.current || colRes.items[0]?.id;
      if (targetId && colRes.items.some((c) => c.id === targetId)) {
        const detail = await collectionsApi.get(targetId);
        setSelectedDetail(detail);
      } else if (colRes.items.length === 0) {
        setSelectedDetail(null);
      }
    } catch (err) {
      setError(extractApiError(err, "Failed to load collections."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadCollections();
  }, [loadCollections]);

  const selectCollection = async (id: string) => {
    try {
      const detail = await collectionsApi.get(id);
      setSelectedDetail(detail);
    } catch (err) {
      showToast("error", "Failed to load collection", extractApiError(err));
    }
  };

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const created = await collectionsApi.create({
        name: newName,
        description: newDescription || undefined,
        color: newColor,
      });
      showToast("success", "Collection created", created.name);
      setCreateOpen(false);
      setNewName("");
      setNewDescription("");
      const detail = await collectionsApi.get(created.id);
      setSelectedDetail(detail);
      void loadCollections();
    } catch (err) {
      showToast("error", "Create failed", extractApiError(err));
    }
  };

  const handleUpdateCollection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDetail || !editName.trim()) return;
    try {
      const updated = await collectionsApi.update(selectedDetail.id, {
        name: editName.trim(),
        description: editDescription.trim() || undefined,
        color: editColor,
      });
      setSelectedDetail(updated);
      setEditOpen(false);
      showToast("success", "Collection updated", updated.name);
      void loadCollections();
    } catch (err) {
      showToast("error", "Update failed", extractApiError(err));
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await collectionsApi.remove(id);
      showToast("success", "Collection deleted");
      if (selectedDetail?.id === id) {
        setSelectedDetail(null);
      }
      void loadCollections();
    } catch (err) {
      showToast("error", "Delete failed", extractApiError(err));
    }
  };

  const handleAddDoc = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedDetail || !docToAdd) return;
    try {
      const updated = await collectionsApi.addDocuments(selectedDetail.id, [docToAdd]);
      setSelectedDetail(updated);
      setAddDocOpen(false);
      setDocToAdd("");
      showToast("success", "Document added to collection");
      void loadCollections();
    } catch (err) {
      showToast("error", "Add failed", extractApiError(err));
    }
  };

  const handleRemoveDoc = async (docId: string) => {
    if (!selectedDetail) return;
    try {
      await collectionsApi.removeDocument(selectedDetail.id, docId);
      const updated = await collectionsApi.get(selectedDetail.id);
      setSelectedDetail(updated);
      showToast("info", "Removed from collection");
      void loadCollections();
    } catch (err) {
      showToast("error", "Remove failed", extractApiError(err));
    }
  };

  if (loading) return <LoadingState label="Loading collections..." />;
  if (error) return <ErrorState message={error} onRetry={() => void loadCollections()} />;

  const memberIds = new Set(selectedDetail?.documents.map((d) => d.id) ?? []);
  const availableDocs = allDocs.filter((d) => !memberIds.has(d.id));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">Collections</h1>
          <p className="text-sm text-slate-500">
            Group related documents into focused workspaces for scoped search and AI chat.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setCreateOpen(true)}
          className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
        >
          <FolderPlus className="h-4 w-4" />
          New Collection
        </button>
      </div>

      {collections.length === 0 ? (
        <EmptyState
          title="No collections created yet"
          description="Create a collection to organize documents by project, client, or topic."
          action={
            <button
              type="button"
              onClick={() => setCreateOpen(true)}
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
            >
              Create First Collection
            </button>
          }
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-3">
            {collections.map((col) => {
              const active = selectedDetail?.id === col.id;
              return (
                <Card
                  key={col.id}
                  className={`cursor-pointer p-4 transition ${
                    active ? "border-indigo-500 ring-2 ring-indigo-500/20" : "hover:border-slate-300"
                  }`}
                >
                  <div
                    className="flex items-start justify-between gap-2"
                    onClick={() => void selectCollection(col.id)}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span
                          className="h-3 w-3 shrink-0 rounded-full"
                          style={{ backgroundColor: col.color || "#4F46E5" }}
                        />
                        <p className="truncate text-sm font-semibold text-slate-900">{col.name}</p>
                      </div>
                      <p className="mt-1 text-xs text-slate-500">
                        {col.document_count} doc{col.document_count === 1 ? "" : "s"} ·{" "}
                        {formatBytes(col.total_size_bytes)}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        void handleDelete(col.id);
                      }}
                      className="rounded-lg p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                      title="Delete collection"
                    >
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </div>
                </Card>
              );
            })}
          </div>

          <Card className="p-6 lg:col-span-2">
            {!selectedDetail ? (
              <EmptyState
                title="Select a collection"
                description="Choose a collection on the left to inspect and manage its documents."
              />
            ) : (
              <div className="space-y-5">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-100 pb-4">
                  <div>
                    <h2 className="text-lg font-bold text-slate-900">{selectedDetail.name}</h2>
                    {selectedDetail.description && (
                      <p className="mt-1 text-xs text-slate-500">{selectedDetail.description}</p>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Link
                      to={`/assistant?collectionId=${selectedDetail.id}`}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                    >
                      <Bot className="h-4 w-4" />
                      Chat with Collection
                    </Link>
                    <button
                      type="button"
                      onClick={() => {
                        setEditName(selectedDetail.name);
                        setEditDescription(selectedDetail.description || "");
                        setEditColor(selectedDetail.color || "#4F46E5");
                        setEditOpen(true);
                      }}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                      Edit
                    </button>
                    <button
                      type="button"
                      onClick={() => setAddDocOpen(true)}
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                    >
                      <Plus className="h-4 w-4" />
                      Add Document
                    </button>
                  </div>
                </div>

                {selectedDetail.documents.length === 0 ? (
                  <EmptyState
                    title="Collection is empty"
                    description="Add existing documents from your library into this collection."
                  />
                ) : (
                  <div className="divide-y divide-slate-100">
                    {selectedDetail.documents.map((doc) => (
                      <div key={doc.id} className="flex items-center justify-between gap-3 py-3">
                        <div className="min-w-0">
                          <Link
                            to={`/documents/${doc.id}`}
                            className="block truncate text-sm font-semibold text-slate-900 hover:text-indigo-600"
                          >
                            {doc.title}
                          </Link>
                          <p className="text-xs text-slate-500">
                            {doc.file_extension.toUpperCase()} · {formatBytes(doc.file_size_bytes)}
                          </p>
                        </div>
                        <div className="flex items-center gap-2">
                          <StatusBadge status={doc.processing_status} />
                          <button
                            type="button"
                            onClick={() => void handleRemoveDoc(doc.id)}
                            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-rose-600"
                            title="Remove from collection"
                          >
                            <X className="h-4 w-4" />
                          </button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </Card>
        </div>
      )}

      <Modal open={createOpen} title="Create Collection" onClose={() => setCreateOpen(false)}>
        <form onSubmit={(e) => void handleCreate(e)} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700">Name</label>
            <input
              type="text"
              required
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="e.g. Q4 Financial Reports"
              className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Description</label>
            <textarea
              value={newDescription}
              onChange={(e) => setNewDescription(e.target.value)}
              rows={2}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Badge Color</label>
            <input
              type="color"
              value={newColor}
              onChange={(e) => setNewColor(e.target.value)}
              className="mt-1 h-9 w-16 cursor-pointer rounded-lg border border-slate-200"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setCreateOpen(false)}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
            >
              Create
            </button>
          </div>
        </form>
      </Modal>

      <Modal
        open={addDocOpen}
        title={`Add Document to ${selectedDetail?.name || "Collection"}`}
        onClose={() => setAddDocOpen(false)}
      >
        {availableDocs.length === 0 ? (
          <p className="text-sm text-slate-500">All of your documents are already in this collection.</p>
        ) : (
          <form onSubmit={(e) => void handleAddDoc(e)} className="space-y-4">
            <select
              required
              value={docToAdd}
              onChange={(e) => setDocToAdd(e.target.value)}
              className="w-full rounded-xl border border-slate-200 px-3 py-2.5 text-sm"
            >
              <option value="">Select a document...</option>
              {availableDocs.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title} ({d.file_extension.toUpperCase()})
                </option>
              ))}
            </select>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setAddDocOpen(false)}
                className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600"
              >
                Cancel
              </button>
              <button
                type="submit"
                className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
              >
                Add Document
              </button>
            </div>
          </form>
        )}
      </Modal>
      <Modal open={editOpen} title="Edit Collection" onClose={() => setEditOpen(false)}>
        <form onSubmit={(e) => void handleUpdateCollection(e)} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700">Name</label>
            <input
              type="text"
              required
              value={editName}
              onChange={(e) => setEditName(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Description</label>
            <textarea
              value={editDescription}
              onChange={(e) => setEditDescription(e.target.value)}
              rows={2}
              className="mt-1 w-full rounded-xl border border-slate-200 px-3.5 py-2 text-sm"
            />
          </div>
          <div>
            <label className="block text-xs font-semibold text-slate-700">Badge Color</label>
            <input
              type="color"
              value={editColor}
              onChange={(e) => setEditColor(e.target.value)}
              className="mt-1 h-9 w-16 cursor-pointer rounded-lg border border-slate-200"
            />
          </div>
          <div className="flex justify-end gap-2">
            <button
              type="button"
              onClick={() => setEditOpen(false)}
              className="rounded-xl border border-slate-200 px-4 py-2 text-xs font-semibold text-slate-600"
            >
              Cancel
            </button>
            <button
              type="submit"
              className="rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white"
            >
              Save Changes
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
