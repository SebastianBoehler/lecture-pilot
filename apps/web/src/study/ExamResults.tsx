import { browserGradesPending } from "./query";
import { useCopy, Withheld } from "./ui";
import { Stem } from "./AnswerEditor";
import { GradeSummary } from "./Feedback";
import type { Attempt, Mock } from "./attemptTypes";

import type { Go } from "../shell/appRoute";
export function Results({
  cid,
  go,
  results,
  summary,
}: {
  summary: Mock["summary"];
  cid: string;
  go: Go;
  results: Attempt[];
}) {
  const c = useCopy();
  const withheld =
    summary?.withheld || results.some((a) => a.self_mark === "pending" || a.grade?.withheld);
  const incomplete = results.some(
    ({ grade }) =>
      !grade ||
      grade.status !== "done" ||
      (!grade.withheld && (grade.uncertain || grade.disputed || grade.score == null)),
  );
  return (
    <>
      <h2>{c("Exam results", "Prüfungsergebnis")}</h2>
      {browserGradesPending(results) && <p role="status">{c("Grading…", "Bewertung läuft…")}</p>}
      {withheld && (
        <p>
          {c(
            "Review each answer to self-mark or skip before seeing the totals.",
            "Bewerte jede Antwort selbst oder überspringe die Selbstbewertung, um die Summe zu sehen.",
          )}
        </p>
      )}
      {!withheld && incomplete && (
        <p role="status">
          {c(
            "Result incomplete. Review the outstanding answers.",
            "Ergebnis unvollständig. Prüfe die offenen Antworten.",
          )}
        </p>
      )}
      {!withheld && !incomplete && summary && (
        <p>
          {c("Total", "Gesamt")} · {summary.score} / {summary.max_score} ·{" "}
          {c("Verified", "Bestätigt")} {summary.verified_score}
        </p>
      )}
      {!withheld &&
        !incomplete &&
        summary?.by_concept.map((row) => (
          <p key={row.concept_id}>
            <strong>{row.title}</strong> · {row.score}/{row.max_score} ·{" "}
            {row.named_errors.join(", ")}
          </p>
        ))}
      {results.map((a, i) => (
        <section className="line" key={a.attempt_id}>
          <h3>
            {c("Question", "Aufgabe")} {i + 1}
          </h3>
          <Stem item={a.item} />
          {a.grade?.withheld && <Withheld />}
          {a.self_mark !== "pending" && a.grade?.status === "done" && !a.grade.withheld && (
            <GradeSummary grade={a.grade} />
          )}
          {a.self_mark !== "pending" && !a.grade?.withheld && a.grade?.status === "failed" && (
            <p role="alert">{a.grade.error}</p>
          )}
          <button onClick={() => go({ view: "attempt", courseId: cid, attemptId: a.attempt_id })}>
            {c("Review answer", "Antwort prüfen")}
          </button>
        </section>
      ))}
    </>
  );
}
