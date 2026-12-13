import { useEffect, type ReactNode } from "react";
import { useQueryClient, useMutation } from "@tanstack/react-query";
import { MaterialLibrary, confirmRelease, type Edit } from "../courses/MaterialLibrary";
import { Preparation } from "./Preparation";
import { knowledge, write, id } from "./api";
import { useJob } from "./query";
import type { Material, Ingestion } from "./types";
import type { CourseMaterialFile } from "../shared/courseApi";
import { Loading, Problem, useCopy } from "./ui";

type Props = {
  cid: string;
  stored: CourseMaterialFile[];
  uploading: boolean;
  changedFiles: boolean;
  prepared: () => void;
  remove: (path: string) => void;
  onReady: () => void;
  children: ReactNode;
  reload: () => Promise<void>;
};
export function IngestionPanel({
  cid,
  stored,
  uploading,
  changedFiles,
  prepared,
  remove,
  onReady,
  children,
  reload,
}: Props) {
  const c = useCopy();
  const client = useQueryClient();
  const base = knowledge(cid);
  const path = base + "/status";
  const status = useJob<Ingestion>(path, (s) => s.state === "running");
  const data = status.data;
  const action = useMutation({
    mutationFn: async (edit: Edit | null) => {
      if (!edit) return write<Ingestion>(base + "/ingest");
      await write<Material>(
        base + "/materials/" + edit.path.split("/").map(id).join("/"),
        edit.change,
        "PATCH",
      );
      return null;
    },
    onSuccess: async (s) => {
      if (s) {
        prepared();
        client.setQueryData([path], s);
      } else await client.invalidateQueries({ queryKey: [path], exact: true });
    },
  });
  const running = data?.state === "running";
  useEffect(() => {
    if (!data || running) return;
    void client.invalidateQueries({
      predicate: (q) => String(q.queryKey[0]).startsWith("/study/today?"),
    });
  }, [data, running, client]);
  useEffect(() => {
    if (data?.state === "done" || data?.state === "partial") void reload();
  }, [data?.state, reload]);
  if (!data) return <Loading query={status} />;
  const busy = uploading || action.isPending || running;
  const waiting = data.files.filter((f) => f.seal_decision_pending);
  const failed = stored.filter((f) => f.status === "failed");
  const hasFiles = stored.length > 0;
  // Uploads and removals can leave an older successful knowledge snapshot in place.
  const paths = new Set(stored.map((f) => f.path));
  const stale =
    changedFiles ||
    data.stale ||
    paths.size !== data.files.length ||
    data.files.some((f) => !paths.has(f.path));
  return (
    <>
      {!running &&
        (!hasFiles || uploading ? (
          children
        ) : (
          <details className="add-materials">
            <summary>{c("Add more files", "Weitere Dateien hinzufügen")}</summary>
            {children}
          </details>
        ))}
      <Problem error={status.error} retry={status.refetch} />
      <Problem error={action.error} />
      {!running &&
        waiting.map((f) => (
          <section className="study" key={f.path}>
            <h2>{c("Reserve your only past exam?", "Einzige Altklausur reservieren?")}</h2>
            <p>
              {c(
                "We recommend saving it for one practice exam. The questions and solutions will stay out of lessons and everyday practice.",
                "Wir empfehlen, sie für eine Probeklausur aufzuheben. Aufgaben und Lösungen bleiben aus Lektionen und täglichen Übungen ausgeschlossen.",
              )}
            </p>
            <fieldset className="row" disabled={busy}>
              <button
                className="primary-button"
                onClick={() => action.mutate({ path: f.path, change: { sealed: true } })}
              >
                {c("Reserve exam", "Klausur reservieren")}
              </button>
              <button
                onClick={() => {
                  if (confirmRelease(c)) action.mutate({ path: f.path, change: { sealed: false } });
                }}
              >
                {c("Use for practice", "Zum Üben verwenden")}
              </button>
            </fieldset>
          </section>
        ))}
      {!!failed.length && !running && (
        <p role="alert">
          {failed.length}{" "}
          {failed.length === 1
            ? c(
                "file needs attention. Check the original file and upload it again.",
                "Datei erfordert deine Aufmerksamkeit. Prüfe die Originaldatei und lade sie erneut hoch.",
              )
            : c(
                "files need attention. Check the original files and upload them again.",
                "Dateien erfordern deine Aufmerksamkeit. Prüfe die Originaldateien und lade sie erneut hoch.",
              )}
        </p>
      )}
      {!uploading && (!failed.length || running) && (
        <Preparation
          data={{ ...data, stale }}
          prepare={() => action.mutate(null)}
          onReady={onReady}
          disabled={busy || !!status.error}
          hasFiles={hasFiles}
        />
      )}
      {!running && !uploading && (
        <MaterialLibrary
          files={data.files}
          stored={stored}
          disabled={busy}
          edit={(edit) => action.mutate(edit)}
          remove={remove}
        />
      )}
    </>
  );
}
