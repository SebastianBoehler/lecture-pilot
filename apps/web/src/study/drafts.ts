import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { Draft } from "./attemptTypes";
import { emptyDraft } from "./AnswerEditor";
import { useCopy } from "./ui";

// Store the small text fields synchronously. Let IndexedDB clone image files without base64.
function photos(key: string, files?: File[]): Promise<File[]> {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open("lecturepilot-drafts", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("photos");
    open.onerror = () => reject(open.error);
    open.onsuccess = () => {
      const db = open.result;
      const tx = db.transaction("photos", files ? "readwrite" : "readonly");
      const store = tx.objectStore("photos");
      const operation = files
        ? files.length
          ? store.put(files, key)
          : store.delete(key)
        : store.get(key);
      tx.oncomplete = () => resolve(files ?? operation.result);
      tx.onabort = () => reject(tx.error);
      db.close();
    };
  });
}
export function hasInk(key: string) {
  try {
    return !!localStorage.getItem(key + ":ink");
  } catch {
    return false;
  }
}
export function clearDraft(path: string) {
  const key = "study:" + path;
  try {
    localStorage.removeItem(key);
    localStorage.removeItem(key + ":ink");
    if ("indexedDB" in window) void photos(key, []).catch(() => {});
  } catch {
    /* Storage can be disabled. The server commit is authoritative. */
  }
}
export function useDraft(path: string) {
  const c = useCopy();
  const key = "study:" + path;
  const [initial] = useState(() => {
    try {
      const stored = localStorage.getItem(key);
      return {
        draft: stored ? (JSON.parse(stored) as Draft) : emptyDraft(),
        ink: hasInk(key),
        failed: false,
      };
    } catch {
      return { draft: emptyDraft(), ink: false, failed: true };
    }
  });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [failed, setFailed] = useState(initial.failed);
  const [ink, onInk] = useState(initial.ink);
  const hasPhotos = initial.draft.images.length > 0;
  const load = useQuery({
    queryKey: ["draft", key],
    enabled: hasPhotos && !draft,
    queryFn: async () => {
      const files = await photos(key);
      if (!files || files.length !== initial.draft.images.length)
        throw Error(c("Could not restore photos.", "Fotos konnten nicht geladen werden."));
      return files;
    },
  });
  const current = draft ?? { ...initial.draft, images: load.data ?? [] };
  function change(next: Draft) {
    setDraft(next);
    try {
      localStorage.setItem(
        key,
        JSON.stringify({ ...next, images: next.images.map((f) => f.name) }),
      );
      if (next.images !== current.images)
        void photos(key, next.images).catch(() => setFailed(true));
    } catch {
      setFailed(true);
    }
  }
  return {
    current,
    change,
    ink,
    onInk,
    key,
    loading: hasPhotos && !draft && load.isFetching,
    restoreError: !draft ? load.error : null,
    retry: load.refetch,
    error: failed
      ? c(
          "Draft could not be saved on this device.",
          "Entwurf konnte nicht lokal gespeichert werden.",
        )
      : null,
  };
}
