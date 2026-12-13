import { materialName } from "../courses/materialName";
import { useQueryClient, useMutation } from "@tanstack/react-query";
import { knowledge, write, id } from "./api";
import { useJob } from "./query";
import { roles, type Material, type Ingestion } from "./types";
import { Loading, Problem, useCopy } from "./ui";

type Edit = { path: string; change: Partial<Pick<Material, "role" | "sealed" | "pairs_with">> };
export function IngestionPanel({ cid, uploading }: { cid: string; uploading: boolean }) {
  const c = useCopy();
  const client = useQueryClient();
  const base = knowledge(cid);
  const path = base + "/status";
  const status = useJob<Ingestion>(path, (s) => s.state === "running");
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
      if (s) client.setQueryData([path], s);
      else await client.invalidateQueries({ queryKey: [path], exact: true });
    },
  });
  const data = status.data;
  if (!data) return <Loading query={status} />;
  const busy = uploading || action.isPending || data.state === "running";
  const labels = {
    slides: c("Slides", "Folien"),
    notes: c("Notes", "Notizen"),
    script: c("Script", "Skript"),
    exercise_sheet: c("Exercise sheet", "Übungsblatt"),
    solution: c("Solution", "Lösung"),
    past_exam: c("Past exam", "Altklausur"),
    past_exam_solution: c("Past exam solution", "Klausurlösung"),
    formula_sheet: c("Formula sheet", "Formelsammlung"),
    other: c("Other", "Sonstiges"),
  };
  const name = (file: Material) =>
    materialName(
      file.path,
      data.files.indexOf(file),
      file.role ? labels[file.role] : c("File", "Datei"),
    );
  const states = {
    interrupted: c("Build was interrupted", "Verarbeitung wurde unterbrochen"),
    idle: c("Not started", "Nicht gestartet"),
    running: c("Processing", "In Bearbeitung"),
    partial: c("Incomplete", "Unvollständig"),
    failed: c("Failed", "Fehlgeschlagen"),
    done: c("Complete", "Abgeschlossen"),
    pending: c("Waiting", "Wartet"),
    extracting: c("Extracting", "Wird ausgelesen"),
    ready: c("Ready", "Bereit"),
  };
  const counts = data.counts;
  return (
    <section className="study">
      <div className="row">
        <button
          className="primary-button"
          disabled={busy || data.files.some((f) => f.seal_decision_pending)}
          onClick={() => action.mutate(null)}
        >
          {data.state === "interrupted"
            ? c("Retry", "Erneut versuchen")
            : c("Process materials", "Materialien verarbeiten")}
        </button>
        <span role="status">{states[data.state]}</span>
        {data.cost_usd_estimate != null && (
          <small>
            {c("Estimated cost", "Geschätzte Kosten")} · {data.cost_usd_estimate.toFixed(3)} USD
          </small>
        )}
      </div>
      <Problem error={status.error} retry={status.refetch} />
      <Problem error={action.error} />
      {data.steps.map((s) => (
        <div className="row" key={s.name}>
          {s.name} · {states[s.state as keyof typeof states] ?? s.state}{" "}
          <progress
            aria-label={s.name}
            value={s.total == null ? undefined : s.done}
            max={s.total || undefined}
          />
          {s.total == null ? s.done : s.done + "/" + s.total}
          {s.error && <span role="alert">{s.error}</span>}
        </div>
      ))}
      {data.warnings.map((w, i) => (
        <p key={i} role="alert">
          {w}
        </p>
      ))}
      {data.state !== "idle" && (
        <p>
          {counts.concepts} {c("concepts", "Konzepte")} · {counts.items_authentic}{" "}
          {c("authentic items", "Originalaufgaben")} · {counts.items_generated}{" "}
          {c("generated", "generiert")} · {counts.items_hidden} {c("hidden", "ausgeblendet")}
        </p>
      )}
      {data.files.map((f) => {
        const change = (patch: Edit["change"]) => action.mutate({ path: f.path, change: patch });
        return (
          <fieldset className="line" key={f.path} disabled={busy}>
            <legend title={f.path}>{name(f)}</legend>
            <div className="row">
              <select
                aria-label={c("Role", "Rolle") + " · " + name(f)}
                value={f.role ?? ""}
                disabled={f.status !== "ready" || f.role == null}
                onChange={(e) => change({ role: e.target.value as Material["role"] })}
              >
                {f.role == null && (
                  <option value="" disabled>
                    {c("Unclassified", "Noch nicht zugeordnet")}
                  </option>
                )}
                {roles.map((r) => (
                  <option key={r} value={r}>
                    {labels[r]}
                  </option>
                ))}
              </select>
              <select
                aria-label={c("Pair with", "Verknüpfen mit") + " · " + name(f)}
                value={f.pairs_with ?? ""}
                onChange={(e) => change({ pairs_with: e.target.value || null })}
              >
                <option value="">{c("Unpaired", "Ohne Zuordnung")}</option>
                {data.files
                  .filter((g) => g.path !== f.path)
                  .map((g) => (
                    <option key={g.path} value={g.path}>
                      {name(g)}
                    </option>
                  ))}
              </select>
              <small>
                {states[f.status]} · {f.pages_extracted}/{f.page_count} {c("pages", "Seiten")}
              </small>
              {f.seal_decision_pending ? (
                <>
                  <p>
                    {c(
                      "Reserve your only past exam for a timed test? Sealing excludes it and its solution from practice.",
                      "Die einzige Altklausur für eine Prüfung reservieren? Die Klausur und ihre Lösung bleiben dann vom Üben ausgeschlossen.",
                    )}
                  </p>
                  <button onClick={() => change({ sealed: true })}>
                    {c("Seal paper", "Klausur versiegeln")}
                  </button>
                  <button onClick={() => change({ sealed: false })}>
                    {c("Use for practice", "Zum Üben verwenden")}
                  </button>
                </>
              ) : (
                (f.role === "past_exam" || f.role === "past_exam_solution" || f.sealed) && (
                  <label>
                    <input
                      type="checkbox"
                      checked={f.sealed}
                      onChange={(e) => {
                        if (
                          e.target.checked ||
                          window.confirm(
                            c(
                              "Unseal this exam? Processing can expose the paper and its solutions to practice, lessons and models. This cannot be undone.",
                              "Klausur entsiegeln? Die Verarbeitung kann Aufgaben und Lösungen in Übungen, Lektionen und Modellanfragen offenlegen. Das ist unumkehrbar.",
                            ),
                          )
                        )
                          change({ sealed: e.target.checked });
                      }}
                    />
                    {c("Sealed", "Versiegelt")}
                  </label>
                )
              )}
            </div>
            {f.error && <p role="alert">{f.error}</p>}
          </fieldset>
        );
      })}
    </section>
  );
}
