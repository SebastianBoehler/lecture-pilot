import { useQueryClient } from "@tanstack/react-query";
import { knowledge } from "../study/api";
import { useCallback, useEffect, useRef, useState } from "react";

import {
  deleteMaterial,
  listMaterials,
  uploadMaterials,
  type CourseMaterials,
} from "../shared/courseApi";
import { errorMessage } from "../shared/errorMessage";
import { useI18n } from "../i18n/i18n";
import {
  preflightMaterialFiles,
  uploadBatches,
  type UploadRejectionReason,
} from "./materialUpload";

export type UploadItem = {
  path: string;
  size: number;
  status: "unchanged" | "ignored" | "queued" | "uploading" | "uploaded" | "rejected";
  /** A local preflight reason, translated by the view. */
  reason?: UploadRejectionReason;
  maxBytes?: number;
  /** The server's rejection message, shown verbatim. */
  error?: string;
};

export function useCourseMaterials(courseId: string, refresh: () => Promise<void>) {
  const client = useQueryClient();
  function changed() {
    void refresh();
    void client.invalidateQueries({ queryKey: [knowledge(courseId) + "/status"] });
  }

  const [materials, setMaterials] = useState<CourseMaterials | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [changedFiles, setChangedFiles] = useState(false);
  const [uploads, setUploads] = useState<UploadItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const { t } = useI18n();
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

  async function upload(files: File[]) {
    if (!files.length || uploading) return;
    const { accepted, excluded } = preflightMaterialFiles(
      files,
      materials?.supported_uploads ?? [],
    );
    const update = (paths: Set<string>, change: (item: UploadItem) => UploadItem) =>
      setUploads((current) =>
        current.map((item) => (!item.reason && paths.has(item.path) ? change(item) : item)),
      );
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
        const payload = await uploadMaterials(courseId, batch);
        setMaterials(payload);
        if (payload.results.some((r) => r.status === "uploaded" && !r.unchanged))
          setChangedFiles(true);
        const results = new Map(payload.results.map((result) => [result.path, result]));
        update(paths, (item) => {
          const result = results.get(item.path);
          if (!result) return { ...item, status: "rejected", error: t("materials.noResult") };
          return {
            ...item,
            status: result.status === "uploaded" && result.unchanged ? "unchanged" : result.status,
            error: result.error ?? undefined,
          };
        });
      } catch (reason) {
        const message = errorMessage(reason, "Upload failed.");
        update(paths, (item) => ({ ...item, status: "rejected", error: message }));
      }
    }
    setUploading(false);
    changed();
  }

  async function remove(path: string) {
    try {
      await deleteMaterial(courseId, path);
      setChangedFiles(true);
      await reload();
      changed();
    } catch (reason) {
      setError(errorMessage(reason, "The file could not be deleted."));
    }
  }

  return {
    materials,
    error,
    changedFiles,
    prepared: () => setChangedFiles(false),
    uploads,
    uploading,
    upload,
    remove,
    reload,
  };
}
