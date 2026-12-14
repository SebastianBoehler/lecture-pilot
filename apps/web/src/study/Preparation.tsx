import type { Ingestion } from "./types";
import { useCopy } from "./ui";

export function Preparation({
  data,
  prepare,
  onReady,
  disabled,
  hasFiles,
}: {
  data: Ingestion;
  prepare: () => void;
  onReady: () => void;
  disabled: boolean;
  hasFiles: boolean;
}) {
  const c = useCopy();
  const running = data.state === "running",
    ready = data.state === "done" && !data.stale;
  const counts = data.counts;
  const active = data.steps.find((s) => s.state === "running");
  function activity(name: string) {
    switch (name.toLowerCase()) {
      case "extract":
        return c("Reading your files", "Dateien werden gelesen");
      case "role":
        return c("Sorting your files", "Dateien werden zugeordnet");
      case "edges":
      case "merge":
      case "candidates":
        return c("Connecting topics", "Themen werden verknüpft");
      case "solutions":
      case "criteria":
      case "ground":
      case "sealed-criteria":
      case "gap-critic":
      case "gap-repair":
        return c(
          "Checking answers and marking criteria",
          "Antworten und Bewertungskriterien werden geprüft",
        );
      default:
        return c("Preparing practice questions", "Übungsaufgaben werden vorbereitet");
    }
  }
  const labels = {
    idle: c("Start preparing your course", "Kurs vorbereiten"),
    running: active ? activity(active.name) : c("Preparing your course", "Kurs wird vorbereitet"),
    failed: c("Preparation failed", "Vorbereitung fehlgeschlagen"),
    partial: c("Some materials need attention", "Einige Materialien müssen geprüft werden"),
    interrupted: c("Preparation was interrupted", "Vorbereitung wurde unterbrochen"),
    done: ready
      ? c("Ready to study", "Bereit zum Lernen")
      : c("Update your course", "Kurs aktualisieren"),
  };
  const blocked = data.seal_decision_pending || data.files.some((f) => f.seal_decision_pending);
  const total = active?.total;
  const errors = [
    ...new Set([data.error, ...data.steps.map((s) => s.error), ...data.warnings].filter(Boolean)),
  ];
  if (!hasFiles && !running) return null;
  return (
    <section className="study preparation">
      {!blocked && <h2 role="status">{labels[data.state]}</h2>}
      {running && (
        <>
          <progress
            aria-label={labels.running}
            value={total ? active?.done : undefined}
            max={total || undefined}
          />
          <p>
            {total ? active?.done + " / " + total + " · " : ""}
            {c(
              "You can leave this page while LecturePilot works.",
              "Du kannst die Seite während der Vorbereitung verlassen.",
            )}
          </p>
        </>
      )}
      {ready && (
        <p>
          {counts.concepts} {c("topics", "Themen")} ·{" "}
          {counts.items_authentic + counts.items_generated}{" "}
          {c("practice questions", "Übungsaufgaben")}
        </p>
      )}
      {!blocked && !running && !ready && (
        <p>
          {data.state === "failed" || data.state === "partial"
            ? c(
                "Check the files and details below, then retry. Completed work is reused.",
                "Prüfe die Dateien und Details unten und versuche es erneut. Erledigte Schritte bleiben erhalten.",
              )
            : c(
                "LecturePilot sends course material to your configured model provider to prepare practice questions. Charges may apply.",
                "LecturePilot sendet Kursmaterial zur Erstellung von Übungsaufgaben an deinen Modellanbieter. Dabei können Kosten entstehen.",
              )}
        </p>
      )}
      {!blocked &&
        !running &&
        (ready ? (
          <button className="primary-button" disabled={disabled} onClick={onReady}>
            {c("Go to Today", "Zu Heute")}
          </button>
        ) : (
          <button className="primary-button" disabled={disabled || !hasFiles} onClick={prepare}>
            {data.state === "idle"
              ? c("Prepare course", "Kurs vorbereiten")
              : data.state === "done"
                ? c("Update course", "Kurs aktualisieren")
                : c("Retry", "Erneut versuchen")}
          </button>
        ))}
      {(errors.length > 0 || data.cost_usd_estimate != null || data.steps.length > 0) && (
        <details>
          <summary>
            {c("Preparation details", "Details zur Vorbereitung")}
            {errors.length > 0 && " · " + errors.length + " " + c("notices", "Hinweise")}
          </summary>
          {errors.map((e) => (
            <p key={e}>{e}</p>
          ))}
          {data.cost_usd_estimate != null && (
            <p>
              {c("Estimated cost", "Geschätzte Kosten")} · {data.cost_usd_estimate.toFixed(3)} USD
            </p>
          )}
          {data.state !== "idle" && (
            <p>
              {counts.items_authentic} {c("original questions", "Originalaufgaben")} ·{" "}
              {counts.items_generated} {c("generated", "generiert")} · {counts.items_hidden}{" "}
              {c("hidden", "ausgeblendet")}
            </p>
          )}
          {ready && (
            <button disabled={disabled} onClick={prepare}>
              {c("Prepare again", "Erneut vorbereiten")}
            </button>
          )}
        </details>
      )}
    </section>
  );
}
