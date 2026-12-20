import axios from "axios";

export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  const idx = Math.min(units.length - 1, Math.floor(Math.log(bytes) / Math.log(1024)));
  const value = bytes / 1024 ** idx;
  return `${value >= 10 || idx === 0 ? value.toFixed(0) : value.toFixed(1)} ${units[idx]}`;
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "—";
  return date.toLocaleString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function formatShortDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString(undefined, { month: "short", day: "numeric" });
}

export function extractApiError(err: unknown, fallback = "Something went wrong."): string {
  if (axios.isAxiosError(err)) {
    const data = err.response?.data as
      | { error?: { message?: string; details?: Array<{ msg?: string }> | null }; detail?: string }
      | undefined;
    if (data?.error?.message) {
      if (Array.isArray(data.error.details) && data.error.details.length > 0) {
        const firstDetail = data.error.details[0]?.msg;
        if (firstDetail) return `${data.error.message} (${firstDetail})`;
      }
      return data.error.message;
    }
    if (typeof data?.detail === "string") {
      return data.detail;
    }
    if (err.message) {
      return err.message;
    }
  }
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return fallback;
}

export function formatPageRange(pageNumber: number | null, pageEnd: number | null): string {
  if (pageNumber == null) return "Page n/a";
  if (pageEnd != null && pageEnd !== pageNumber) {
    return `Pages ${pageNumber}–${pageEnd}`;
  }
  return `Page ${pageNumber}`;
}
