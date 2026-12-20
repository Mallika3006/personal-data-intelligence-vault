import { useRef, useState } from "react";
import { FileUp, Loader2, UploadCloud } from "lucide-react";
import { documentsApi } from "../../api/endpoints";
import { useToast } from "../../context/ToastContext";
import type { CollectionItem, DocumentUploadResponse } from "../../types/api";
import { extractApiError } from "../../utils/format";

interface DocumentUploadBoxProps {
  collections?: CollectionItem[];
  defaultCollectionId?: string;
  compact?: boolean;
  onUploaded?: (res: DocumentUploadResponse) => void;
}

export function DocumentUploadBox({
  collections = [],
  defaultCollectionId = "",
  compact = false,
  onUploaded,
}: DocumentUploadBoxProps) {
  const { showToast } = useToast();
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [collectionId, setCollectionId] = useState(defaultCollectionId);

  const handleFiles = async (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const files = Array.from(fileList);
    setUploading(true);
    setProgress(0);
    try {
      const res = await documentsApi.upload(files, {
        collectionId: collectionId || undefined,
        onProgress: setProgress,
      });
      if (res.documents.length > 0) {
        showToast(
          "success",
          `Uploaded ${res.documents.length} document${res.documents.length > 1 ? "s" : ""}`,
          "Queued for background extraction & indexing."
        );
      }
      if (res.errors.length > 0) {
        res.errors.forEach((err) => {
          showToast("error", `Rejected ${err.filename}`, err.message);
        });
      }
      onUploaded?.(res);
    } catch (err) {
      showToast("error", "Upload failed", extractApiError(err));
    } finally {
      setUploading(false);
      setProgress(0);
      if (inputRef.current) inputRef.current.value = "";
    }
  };

  return (
    <div className="space-y-3">
      {collections.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <label htmlFor="upload-collection-select" className="font-medium text-slate-600">
            Target Collection:
          </label>
          <select
            id="upload-collection-select"
            value={collectionId}
            onChange={(e) => setCollectionId(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800 focus:border-indigo-500 focus:outline-none"
          >
            <option value="">None (My Documents only)</option>
            {collections.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>
        </div>
      )}

      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          void handleFiles(e.dataTransfer.files);
        }}
        className={`flex flex-col items-center justify-center rounded-2xl border-2 border-dashed transition ${
          compact ? "p-5" : "p-8"
        } ${
          dragging
            ? "border-indigo-500 bg-indigo-50/70"
            : "border-slate-300 bg-slate-50/70 hover:border-indigo-400 hover:bg-indigo-50/30"
        }`}
      >
        <input
          ref={inputRef}
          type="file"
          multiple
          accept=".pdf,.docx,.txt,.md"
          onChange={(e) => void handleFiles(e.target.files)}
          className="hidden"
          aria-label="Upload documents"
        />

        {uploading ? (
          <div className="flex w-full max-w-xs flex-col items-center gap-2">
            <Loader2 className="h-7 w-7 animate-spin text-indigo-600" />
            <p className="text-xs font-medium text-slate-700">Uploading... {progress}%</p>
            <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
              <div
                className="h-full bg-indigo-600 transition-all duration-150"
                style={{ width: `${progress}%` }}
              />
            </div>
          </div>
        ) : (
          <>
            <div className="rounded-full bg-white p-3 shadow-xs">
              <UploadCloud className="h-6 w-6 text-indigo-600" />
            </div>
            <p className="mt-3 text-sm font-semibold text-slate-800">
              Drop files here or browse your device
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Supports PDF, DOCX, TXT, and Markdown (multi-file upload, up to 25 MB each)
            </p>
            <button
              type="button"
              onClick={() => inputRef.current?.click()}
              className="mt-4 inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-semibold text-white shadow-xs hover:bg-indigo-700"
            >
              <FileUp className="h-4 w-4" />
              Select Files
            </button>
          </>
        )}
      </div>
    </div>
  );
}
