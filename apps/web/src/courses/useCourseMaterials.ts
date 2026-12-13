import { useCallback, useEffect, useRef, useState } from "react";

import {
  deleteMaterial,
  listMaterials,
  uploadMaterials,
  type CourseMaterials,
} from "../shared/courseApi";
import { errorMessage } from "../shared/errorMessage";
import { pollUntil } from "../shared/polling";
import {
  preflightMaterialFiles,
  uploadBatches,
  type UploadRejectionReason,
} from "./materialUpload";

export type UploadItem = {
  path: string;
  size: number;
  status: "queued" | "uploading" | "uploaded" | "rejected";
  /** A local preflight reason, translated by the view. */
  reason?: UploadRejectionReason;
  maxBytes?: number;
  /** The server's rejection message, shown verbatim. */
  error?: string;
};

const POLL = { initialDelayMs: 2_000, maxDelayMs: 10_000, timeoutMs: 30 * 60 * 1000 };

/** Loads a course's materials, uploads files in bounded batches and polls until processed. */
export function useCourseMaterials(courseId: string) {
  const [materials, setMaterials] = useState<CourseMaterials | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [pollVersion, setPollVersion] = useState(0);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  const reload = useCallback(async () => {
    try {
      const next = await listMaterials(courseId);
      if (mounted.current) {
        setMaterials(next);
        setError(null);
      }
    } catch (reason) {
      if (mounted.current) setError(errorMessage(reason, "Materials could not be loaded."));
    }
  }, [courseId]);

  useEffect(() => {
    void reload();
  }, [reload]);

  const processing = Boolean(
    materials?.files.some((file) => file.status === "uploaded" || file.status === "processing"),
  );

  useEffect(() => {
    if (!processing) return;
    const controller = new AbortController();
    pollUntil({
      ...POLL,
      signal: controller.signal,
      poll: async (signal) => {
        const next = await listMaterials(courseId, signal);
        setMaterials(next);
        const pending = next.files.some(
          (file) => file.status === "uploaded" || file.status === "processing",
        );
        return pending ? { done: false } : { done: true, value: next };
      },
    }).catch(() => undefined);
    return () => controller.abort();
  }, [courseId, processing, pollVersion]);

  async function upload(files: File[]) {
    if (!files.length || uploading) return;
    const { accepted, excluded } = preflightMaterialFiles(
      files,
      materials?.supported_uploads ?? [],
    );
    const update = (paths: Set<string>, change: (item: UploadItem) => UploadItem) =>
      setUploads((current) => current.map((item) => (paths.has(item.path) ? change(item) : item)));
    setUploads([
      ...accepted.map(({ file, path }): UploadItem => ({
        path,
        size: file.size,
        status: "queued",
      })),
      ...excluded.map((item): UploadItem => ({ ...item, status: "rejected" })),
    ]);
    setUploading(true);
    for (const batch of uploadBatches(accepted)) {
      const paths = new Set(batch.map((item) => item.path));
      update(paths, (item) => ({ ...item, status: "uploading" }));
      try {
        const results = new Map((await uploadMaterials(courseId, batch)).map((r) => [r.path, r]));
        update(paths, (item) => {
          const result = results.get(item.path);
          if (!result) return { ...item, status: "rejected", error: "No result from the server." };
          return result.status === "uploaded"
            ? { ...item, status: "uploaded" }
            : { ...item, status: "rejected", error: result.error ?? undefined };
        });
      } catch (reason) {
        const message = errorMessage(reason, "Upload failed.");
        update(paths, (item) => ({ ...item, status: "rejected", error: message }));
      }
    }
    setUploading(false);
    await reload();
    setPollVersion((version) => version + 1);
  }

  async function remove(path: string) {
    try {
      await deleteMaterial(courseId, path);
      await reload();
    } catch (reason) {
      setError(errorMessage(reason, "The file could not be deleted."));
    }
  }

  return { materials, error, uploads, uploading, upload, remove, reload };
}
