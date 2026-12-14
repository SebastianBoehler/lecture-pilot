import { ExamPath } from "./ExamPath";
import { useI18n } from "../i18n/i18n";
import { Mastery } from "./Mastery";
import { ApiRequestError } from "../shared/apiRequest";
import { useState } from "react";
import type { Go } from "../shell/appRoute";
import { study } from "./api";
import { useRead, zone } from "./query";
import { localDay } from "../shared/lectureDate";
import { Loading, useCopy, percent, Withheld } from "./ui";
import type { Progress as Report, ShadowReport } from "./types";

export default function Progress({ cid, go }: { cid: string; go: Go }) {
  const c = useCopy();
  const { t } = useI18n();
  const [limit, extend] = useState(5);
  const [diagnostics, show] = useState(false);
  const query = useRead<Report>(study(cid) + "/progress");
  const diagnostic = useRead<ShadowReport>(study(cid) + "/diagnostics", diagnostics);
  if (diagnostics)
    return (
      <section className="study report-body">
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
        {diagnostic.data?.predictions.length === 0 ? (
          <p>
            {c(
              "No predictions yet. Complete a practice question to see the first comparison.",
              "Noch keine Prognosen. Bearbeite eine Aufgabe für den ersten Vergleich.",
            )}
          </p>
        ) : diagnostic.data ? (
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

                  <th>{c("Prediction", "Prognose")}</th>
                  <th>{c("Unaided pass", "Selbstständig bestanden")}</th>
                </tr>
              </thead>
              <tbody>
                {diagnostic.data.predictions.map((row) => (
                  <tr key={row.model + row.attempt_id}>
                    <td>{row.model === "fsrs" ? "FSRS" : "Elo"}</td>

                    <td>{percent(row.p)}</td>
                    <td>
                      {row.withheld ? (
                        <Withheld short />
                      ) : row.outcome ? (
                        c("Yes", "Ja")
                      ) : (
                        c("No", "Nein")
                      )}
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
  if (query.error instanceof ApiRequestError && query.error.status === 409)
    return (
      <div className="study">
        <h2>{c("Progress", "Fortschritt")}</h2>
        <p>
          {c(
            "Prepare your materials before your first practice session.",
            "Bereite deine Materialien vor der ersten Übung vor.",
          )}
        </p>
        <button className="primary-button" onClick={() => go({ view: "materials", courseId: cid })}>
          {c("Open materials", "Materialien öffnen")}
        </button>
      </div>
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
  const bars = [
    [c("Practised", "Geübt"), coverage.touched_weight],
    [c("Mastered", "Beherrscht"), coverage.demonstrated_weight],
  ] as const;
  return (
    <>
      <ExamPath cid={cid} concepts={concepts} />
      <div className="study-spread report">
        <section className="study">
          <h2>{c("Exam coverage", "Prüfungsabdeckung")}</h2>
          <p>
            {c(
              "Topics count by exam weight. A correct answer today moves you on. Mastered means you recalled the topic without help on two different later days.",
              "Themen zählen nach Prüfungsgewicht. Eine richtige Antwort heute bringt dich weiter. Als beherrscht zählt ein Thema erst nach selbstständigem Abruf an zwei verschiedenen späteren Tagen.",
            )}
          </p>
          {bars.map(([label, value]) => (
            <div key={label} className="coverage-row">
              <strong>{label}</strong>
              <span>{percent(value)}</span>
              <meter min={0} max={1} value={value} aria-label={label} aria-valuenow={value} />
            </div>
          ))}
          {o.attempts_committed === 0 && (
            <div className="study line">
              <p>
                {c(
                  "Your first answer will start your practice history.",
                  "Mit deiner ersten Antwort beginnt dein Übungsverlauf.",
                )}
              </p>
              <button
                className="primary-button"
                onClick={() => go({ view: "course", courseId: cid, tab: "today" })}
              >
                {c("Go to Today", "Zu Heute")}
              </button>
            </div>
          )}
          <Mastery
            concepts={concepts}
            onLesson={(conceptId) => go({ view: "lesson", courseId: cid, conceptId })}
          />
          {o.attempts_committed > 0 && (
            <div className="study line">
              <h3>{c("Error log", "Fehlerprotokoll")}</h3>
              {!error_log.length && (
                <p>{c("No recorded errors.", "Keine Fehler aufgezeichnet.")}</p>
              )}
              {error_log.slice(0, limit).map((x) => (
                <button
                  className="review-error"
                  key={x.attempt_id}
                  onClick={() => go({ view: "attempt", courseId: cid, attemptId: x.attempt_id })}
                >
                  {x.withheld ? (
                    <Withheld short />
                  ) : (
                    <>
                      {localDay(x.ts, zone())} ·{" "}
                      {concepts
                        .filter((y) => x.concept_ids.includes(y.id))
                        .map((y) => y.title)
                        .join(", ")}{" "}
                      · {x.named_error}
                      {x.error_severity && " · " + severity[x.error_severity]} ·{" "}
                      {x.corrected
                        ? c("Corrected", "Korrigiert")
                        : x.corrected === false
                          ? c("Correction not yet right", "Korrektur noch nicht gelungen")
                          : c("Correction open", "Korrektur offen")}
                    </>
                  )}
                </button>
              ))}
              {limit < error_log.length && (
                <button onClick={() => extend(limit + 5)}>
                  {c("More errors", "Weitere Fehler")} · {limit} / {error_log.length}
                </button>
              )}
            </div>
          )}
        </section>
        <aside className="study study-margin">
          <h2>{t("study.mock")}</h2>
          <p>{t("study.mockCopy")}</p>
          <button
            className="primary-button"
            onClick={() => go({ view: "course", courseId: cid, tab: "exam" })}
          >
            {t("study.prepare")}
          </button>
          <h3 className="line">{c("Practice history", "Übungsverlauf")}</h3>
          <p>
            {c("Answers submitted", "Abgegebene Antworten")} · {o.attempts_committed}
          </p>

          {o.attempts_committed > 0 && (
            <>
              <h3 className="line">{c("Self-graded passes", "Selbst bewertete Erfolge")}</h3>
              <p>
                {c("Total", "Gesamt")} · {query.data.self_graded.passes} ·{" "}
                {c("Unverified", "Unbestätigt")} · {query.data.self_graded.unverified_passes} ·{" "}
                {c("Verified", "Bestätigt")} · {query.data.self_graded.verified_passes}
              </p>
              <h3 className="line">{c("Confidence and results", "Sicherheit und Ergebnisse")}</h3>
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

              <h3 className="line">{c("Help used", "Genutzte Hilfen")}</h3>
              <p>
                {c("Before committing", "Vor Abgabe")} · {o.assisted_attempts}/
                {o.attempts_committed}
              </p>
              <p>
                {c("Solution or worked step before attempting", "Lösung vor Versuch geöffnet")} ·{" "}
                {o.solution_or_worked_step_before_attempt}/{o.attempts_committed}
              </p>
            </>
          )}
          <button onClick={() => show(true)}>
            {c("Diagnostics · Experimental", "Diagnostik · Experimentell")}
          </button>
        </aside>
      </div>
    </>
  );
}
