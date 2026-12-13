import { useState } from "react";
import type { Go } from "../shell/appRoute";
import { study } from "./api";
import { useRead } from "./query";
import { Loading, useCopy, percent } from "./ui";
import type { Progress as Report } from "./types";

export default function Progress({ cid, go }: { cid: string; go: Go }) {
  const c = useCopy();
  const [diagnostics, show] = useState(false);
  const query = useRead<Report>(study(cid) + "/progress");
  const diagnostic = useRead<Record<string, unknown>>(study(cid) + "/diagnostics", diagnostics);
  if (diagnostics)
    return (
      <section className="study">
        <button onClick={() => show(false)}>
          {c("Back to progress", "Zurück zum Fortschritt")}
        </button>
        <h2>{c("Diagnostics · Experimental", "Diagnostik · Experimentell")}</h2>
        <p>
          {c(
            "FSRS and Elo predictions do not affect the plan or evidence.",
            "FSRS- und Elo-Prognosen ändern weder den Plan noch die Leistungsnachweise.",
          )}
        </p>
        {diagnostic.data ? (
          <pre>{JSON.stringify(diagnostic.data, null, 2)}</pre>
        ) : (
          <Loading query={diagnostic} />
        )}
      </section>
    );
  if (!query.data) return <Loading query={query} />;
  const { coverage, offloading: o, calibration, error_log, concepts } = query.data;
  const high = calibration.filter((x) => x.confidence === 4);
  const full = high.reduce((n, x) => n + x.full_credit, 0);
  const total = high.reduce((n, x) => n + x.attempts, 0);
  return (
    <section className="study">
      <h2>{c("Observed coverage by exam weight", "Beobachtete Abdeckung nach Prüfungsgewicht")}</h2>
      <p>
        {c("Practised", "Geübt")} · {percent(coverage.touched_weight)}{" "}
        <meter min={0} max={1} value={coverage.touched_weight} />
      </p>
      <p>
        {c("Demonstrated after delay", "Mit Abstand nachgewiesen")} ·{" "}
        {percent(coverage.demonstrated_weight)}{" "}
        <meter min={0} max={1} value={coverage.demonstrated_weight} />
      </p>
      <h3>{c("Confidence and results", "Sicherheit und Ergebnisse")}</h3>
      {total > 0 && (
        <p>
          {c(
            full + " of " + total + " high-confidence answers earned full credit.",
            full + " von " + total + " sehr sicheren Antworten erhielten volle Punkte.",
          )}
        </p>
      )}
      <table>
        <thead>
          <tr>
            <th>{c("Confidence", "Sicherheit")}</th>
            <th>{c("Attempts", "Versuche")}</th>
            <th>{c("Full credit", "Volle Punkte")}</th>
          </tr>
        </thead>
        <tbody>
          {calibration.map((row) => (
            <tr key={row.confidence}>
              <td>{row.confidence}/4</td>
              <td>{row.attempts}</td>
              <td>{row.full_credit}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>{c("Help used", "Genutzte Hilfen")}</h3>
      <p>
        {c("Before committing", "Vor Abgabe")} · {o.help_before_commit}/{o.attempts}
      </p>
      <p>
        {c("Solution opened before attempting", "Lösung vor Versuch geöffnet")} ·{" "}
        {o.solution_opened_before_attempt}/{o.attempts}
      </p>
      <h3>{c("Error log", "Fehlerprotokoll")}</h3>
      {!error_log.length && <p>{c("No recorded errors.", "Keine Fehler aufgezeichnet.")}</p>}
      {error_log.map((x) => (
        <button
          key={x.attempt_id + x.concept_id}
          onClick={() => go({ view: "attempt", courseId: cid, attemptId: x.attempt_id })}
        >
          {x.at.slice(0, 10)} · {concepts.find((y) => y.id === x.concept_id)?.title} ·{" "}
          {x.named_error} · {x.severity}
        </button>
      ))}
      <button onClick={() => show(true)}>
        {c("Diagnostics · Experimental", "Diagnostik · Experimentell")}
      </button>
    </section>
  );
}
