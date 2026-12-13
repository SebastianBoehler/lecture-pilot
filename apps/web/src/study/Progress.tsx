import { useState } from "react";
import type { Go } from "../shell/appRoute";
import { study } from "./api";
import { useRead } from "./query";
import { Loading, useCopy, percent, Withheld } from "./ui";
import type { Progress as Report, ShadowReport } from "./types";

export default function Progress({ cid, go }: { cid: string; go: Go }) {
  const c = useCopy();
  const [diagnostics, show] = useState(false);
  const query = useRead<Report>(study(cid) + "/progress");
  const diagnostic = useRead<ShadowReport>(study(cid) + "/diagnostics", diagnostics);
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
          <>
            <h3>{c("Log loss", "Logarithmischer Verlust")}</h3>
            <p>
              {c(
                "Lower values indicate better predictions on recorded attempts.",
                "Niedrigere Werte zeigen genauere Vorhersagen für die erfassten Versuche an.",
              )}
            </p>
            <p>
              FSRS · {diagnostic.data.log_loss.fsrs?.toFixed(3) ?? "—"} · Elo ·{" "}
              {diagnostic.data.log_loss.elo?.toFixed(3) ?? "—"}
            </p>
            <table>
              <thead>
                <tr>
                  <th>{c("Model", "Modell")}</th>
                  <th>{c("Item or family", "Aufgabe oder Gruppe")}</th>
                  <th>{c("Prediction", "Prognose")}</th>
                  <th>{c("Unaided pass", "Selbstständig bestanden")}</th>
                </tr>
              </thead>
              <tbody>
                {diagnostic.data.predictions.map((row) => (
                  <tr key={row.model + row.attempt_id}>
                    <td>{row.model === "fsrs" ? "FSRS" : "Elo"}</td>
                    <td>{row.key}</td>
                    <td>{percent(row.p)}</td>
                    <td>
                      {row.withheld ? <Withheld /> : row.outcome ? c("Yes", "Ja") : c("No", "Nein")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>
        ) : (
          <Loading query={diagnostic} />
        )}
      </section>
    );
  if (!query.data) return <Loading query={query} />;
  const { coverage, offloading: o, calibration, error_log, concepts } = query.data;
  const severity: Record<string, string> = {
    minor: c("Minor", "Leicht"),
    major: c("Major", "Schwer"),
    conceptual: c("Conceptual", "Verständnisfehler"),
  };
  const high = calibration.filter((x) => x.confidence === 4);
  const full = high.reduce((n, x) => n + x.full_credit, 0);
  const total = high.reduce((n, x) => n + x.verified, 0);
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
      <h3>{c("Self-graded passes", "Selbst bewertete Erfolge")}</h3>
      <p>
        {c("Total", "Gesamt")} · {query.data.self_graded.passes} · {c("Unverified", "Unbestätigt")}{" "}
        · {query.data.self_graded.unverified_passes} · {c("Verified", "Bestätigt")} ·{" "}
        {query.data.self_graded.verified_passes}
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
            <th>{c("Verified", "Bestätigt")}</th>
            <th>{c("Unverified", "Unbestätigt")}</th>
            <th>{c("Full credit", "Volle Punkte")}</th>
          </tr>
        </thead>
        <tbody>
          {calibration.map((row) => (
            <tr key={row.confidence}>
              <td>{row.confidence}/4</td>
              <td>{row.verified}</td>
              <td>{row.unverified}</td>
              <td>{row.full_credit}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <h3>{c("Help used", "Genutzte Hilfen")}</h3>
      <p>
        {c("Before committing", "Vor Abgabe")} · {o.assisted_attempts}/{o.attempts_committed}
      </p>
      <p>
        {c("Solution or worked step before attempting", "Lösung vor Versuch geöffnet")} ·{" "}
        {o.solution_or_worked_step_before_attempt}/{o.attempts_committed}
      </p>
      <h3>{c("Error log", "Fehlerprotokoll")}</h3>
      {!error_log.length && <p>{c("No recorded errors.", "Keine Fehler aufgezeichnet.")}</p>}
      {error_log.map((x) => (
        <button
          key={x.attempt_id}
          onClick={() => go({ view: "attempt", courseId: cid, attemptId: x.attempt_id })}
        >
          {x.withheld ? (
            <Withheld />
          ) : (
            <>
              {x.ts.slice(0, 10)} ·{" "}
              {concepts
                .filter((y) => x.concept_ids.includes(y.id))
                .map((y) => y.title)
                .join(", ")}{" "}
              · {x.named_error} {x.error_severity && severity[x.error_severity]}
            </>
          )}
        </button>
      ))}
      <button onClick={() => show(true)}>
        {c("Diagnostics · Experimental", "Diagnostik · Experimentell")}
      </button>
    </section>
  );
}
