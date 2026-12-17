import { useReview } from "./review";
import { useReviewHeading } from "./QuestionJump";
import { SetTotal } from "./SetTotal";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { attemptPath, write } from "./api";
import { Verdicts } from "./Verdicts";
import { ReviewNavigation } from "./ReviewNavigation";
import { Checklist, Reference } from "./Rubric";
import { browserGradesPending } from "./query";
import { useCopy, Withheld, Problem } from "./ui";
import { Stem } from "./AnswerEditor";
import { GradeSummary, Submitted } from "./Feedback";
import type { Attempt, Mock } from "./attemptTypes";

import type { Go } from "../shell/appRoute";
export function Results({
  cid,
  refresh,
  go,
  results,
  summary,
  title,
}: {
  title?: string;
  summary: Mock["summary"];
  cid: string;
  refresh: () => Promise<unknown>;
  go: Go;
  results: Attempt[];
}) {
  const c = useCopy();
  const [selected, select] = useState<number>();
  const review = useReview(results, summary);
  const index = selected ?? review.first;
  const action = review.rows[index]?.action;
  const a = results[index];
  const heading = useReviewHeading(index);
  const client = useQueryClient();
  const mark = useMutation({
    mutationFn: ({ aid, ids }: { aid: string; ids?: string[] }) =>
      write<Attempt>(
        attemptPath(cid, aid) + "/self-mark",
        ids ? { criteria_met: ids } : { skip: true },
      ),
    onSuccess: async (updated) => {
      client.setQueryData([attemptPath(cid, updated.attempt_id)], updated);
      await refresh();
      select(undefined);
    },
  });
  const withheld =
    summary?.withheld || results.some((a) => a.self_mark === "pending" || a.grade?.withheld);
  const incomplete = summary && !summary.withheld && summary.unresolved_items > 0;
  return (
    <>
      <h2>{title ?? c("Exam results", "Prüfungsergebnis")}</h2>
      {browserGradesPending(results) && <p role="status">{c("Grading…", "Bewertung läuft…")}</p>}
      {withheld && (
        <p>
          {c(
            "Review each answer to self-mark or skip before seeing the totals.",
            "Bewerte jede Antwort selbst oder überspringe die Selbstbewertung, um die Summe zu sehen.",
          )}
        </p>
      )}
      {!withheld && <SetTotal summary={summary} />}
      {!withheld && !incomplete && summary && summary.by_concept.length > 0 && (
        <details open={summary.by_concept.length <= 3}>
          <summary>{c("Results by topic", "Ergebnisse nach Thema")}</summary>
          {summary.by_concept.map((row) => (
            <p key={row.concept_id}>
              <strong>{row.title}</strong> · {row.score}/{row.max_score}
              {row.named_errors.length > 0 && " · " + row.named_errors.join(", ")}
            </p>
          ))}
        </details>
      )}
      {a && (
        <div className="study-spread">
          <div className="study">
            <section className="line" key={a.attempt_id}>
              <h3 tabIndex={-1} ref={heading}>
                {c("Question", "Aufgabe")} {index + 1}
              </h3>
              <Stem item={a.item} />
              {a.self_mark === "pending" && a.reveal ? (
                <Mark
                  a={a}
                  pending={mark.isPending}
                  save={(ids) => mark.mutate({ aid: a.attempt_id, ids })}
                />
              ) : (
                a.grade?.withheld && <Withheld />
              )}
              <Problem error={mark.error} />
              {a.self_mark !== "pending" && a.grade?.status === "done" && !a.grade.withheld && (
                <>
                  <GradeSummary grade={a.grade} confidence={a.confidence} />
                  <Verdicts grade={a.grade} reveal={a.reveal} />
                </>
              )}
              {a.self_mark !== "pending" && !a.grade?.withheld && a.grade?.status === "failed" && (
                <p role="alert">
                  {a.grade.error ?? c("Grading failed.", "Bewertung fehlgeschlagen.")}
                </p>
              )}
              <button
                className={action ? "primary-button" : "secondary-button"}
                disabled={mark.isPending}
                onClick={() => go({ view: "attempt", courseId: cid, attemptId: a.attempt_id })}
              >
                {action ?? c("Review answer", "Antwort prüfen")}
              </button>
              {a.self_mark !== "pending" &&
                a.grade?.status === "done" &&
                !a.grade.withheld &&
                a.grade.dispute_allowed &&
                !a.grade.disputed && (
                  <small>
                    {c(
                      "Disagree with the grade? Open the answer and choose “Dispute grade”.",
                      "Du bist mit der Bewertung nicht einverstanden? Öffne die Antwort und wähle „Bewertung anfechten“.",
                    )}
                  </small>
                )}
            </section>
          </div>
          <ReviewNavigation
            review={review}
            go={a.worksheet_id ? undefined : go}
            cid={cid}
            index={index}
            results={results}
            select={(i) => {
              if (!mark.isPending) {
                mark.reset();
                select(i);
              }
            }}
          />
        </div>
      )}
    </>
  );
}
function Mark({
  a,
  pending,
  save,
}: {
  a: Attempt;
  pending: boolean;
  save: (ids?: string[]) => void;
}) {
  const c = useCopy();
  const [met, setMet] = useState<string[]>([]);
  if (!a.reveal) return null;
  return (
    <>
      {a.answer && <Submitted item={a.item} answer={a.answer} />}
      <Reference item={a.item} reveal={a.reveal} />
      <fieldset disabled={pending}>
        <Checklist met={met} setMet={setMet} reveal={a.reveal} />
        <div className="row">
          <button className="primary-button" onClick={() => save(met)}>
            {c("Save self-mark", "Bewertung speichern")}
          </button>
          <button onClick={() => save()}>{c("Skip self-mark", "Bewertung überspringen")}</button>
        </div>
      </fieldset>
    </>
  );
}
