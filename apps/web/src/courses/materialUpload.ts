import { fileRelativePath } from "./materialDrop";
import type { SupportedUpload } from "../shared/courseApi";

export type UploadRejectionReason =
  "duplicate" | "empty" | "oversized" | "unsafe_path" | "unsupported";

export type PreparedUpload = { file: File; path: string };

type UploadPreflightExclusion = {
  path: string;
  size: number;
  reason: UploadRejectionReason;
  /** The size limit that was exceeded, for oversized files. */
  maxBytes?: number;
};

const BATCH_MAX_FILES = 10;
const BATCH_MAX_BYTES = 64 * 1024 * 1024;

/** The path a file is uploaded under: its folder-relative path, or just its name. */
export function materialPath(file: File) {
  return fileRelativePath(file).normalize("NFC");
}

/**
 * Rejects files the server would refuse before any bytes are sent. Without a supported-type
 * list only path, duplicate and empty-file checks apply; the server stays authoritative.
 */
export function preflightMaterialFiles(files: File[], supportedUploads: SupportedUpload[]) {
  const rules = new Map(supportedUploads.map((rule) => [rule.suffix.toLowerCase(), rule]));
  const accepted: PreparedUpload[] = [];
  const excluded: UploadPreflightExclusion[] = [];
  const seen = new Set<string>();
  for (const file of files) {
    const path = materialPath(file);
    const parts = path.split("/");
    const name = parts.at(-1) ?? "";
    const suffix = name.includes(".") ? `.${name.split(".").at(-1)?.toLowerCase()}` : "";
    const rule = rules.get(suffix);
    let reason: UploadRejectionReason | null = null;
    if (
      path.startsWith("/") ||
      parts.some((part) => !part || part === ".." || part.startsWith("."))
    ) {
      reason = "unsafe_path";
    } else if (seen.has(path)) {
      reason = "duplicate";
    } else if (rules.size && !rule) {
      reason = "unsupported";
    } else if (file.size === 0) {
      reason = "empty";
    } else if (rule && file.size > rule.max_bytes) {
      reason = "oversized";
    }
    seen.add(path);
    if (reason) {
      excluded.push({
        path,
        size: file.size,
        reason,
        maxBytes: reason === "oversized" ? rule?.max_bytes : undefined,
      });
    } else {
      accepted.push({ file, path });
    }
  }
  return { accepted, excluded };
}

/** Splits uploads into bounded multipart requests so one large folder never becomes one body. */
export function uploadBatches(
  uploads: PreparedUpload[],
  { maxFiles = BATCH_MAX_FILES, maxBytes = BATCH_MAX_BYTES } = {},
): PreparedUpload[][] {
  const batches: PreparedUpload[][] = [];
  let current: PreparedUpload[] = [];
  let currentBytes = 0;
  for (const upload of uploads) {
    const full = current.length >= maxFiles || currentBytes + upload.file.size > maxBytes;
    if (current.length && full) {
      batches.push(current);
      current = [];
      currentBytes = 0;
    }
    current.push(upload);
    currentBytes += upload.file.size;
  }
  if (current.length) batches.push(current);
  return batches;
}

export function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
