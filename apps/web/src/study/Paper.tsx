import { useReview } from "./review";
import { useReviewHeading } from "./QuestionJump";
import { SetTotal } from "./SetTotal";
import type { Go } from "../shell/appRoute";
import { Confidence } from "./Confidence";
import { useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { apiUrl } from "../shared/api";
import { id, write } from "./api";
import type { Mock } from "./attemptTypes";
import { Problem, useCopy } from "./ui";
import { PaperQuestion } from "./PaperQuestion";
import { ExamTimer, useSeconds } from "./ExamTimer";
import { ReviewNavigation } from "./ReviewNavigation";

export type PaperView = Pick<
  Mock,
  "items" | "course_id" | "timed" | "finished_at" | "results" | "summary" | "now" | "ends_at"
>;
type Props = {
  paper: PaperView;
  path: string;
  refresh: () => Promise<unknown>;
  error: Error | null;
  worksheet?: boolean;
  go: Go;
};
export function Paper({ paper, path, refresh, error, worksheet, go }: Props) {
  const c = useCopy();
  const finished = !!paper.finished_at;
  const left = useSeconds(paper);
  const [ratings, setRatings] = useState<Record<string, number>>({});
  const finish = useMutation({
    mutationFn: () => write(path + "/finish", { confidence: ratings }),
    onSuccess: () => refresh(),
  });
  const waiting = !worksheet && paper.timed && !paper.ends_at;
  const start = useMutation({
    mutationFn: () => write(path + "/start"),
    onSuccess: () => refresh(),
  });
  const [selected, select] = useState<number>();
  const editingRef = useRef(false);
  function canLeave() {
    return (
      !editingRef.current ||
      window.confirm(
        c(
          "Leave this question and discard unsaved changes?",
          "Aufgabe wechseln und ungespeicherte Änderungen verwerfen?",
        ),
      )
    );
  }
  function jump(to: number) {
    if (to === index || !canLeave()) return;
    editingRef.current = false;
    select(to);
  }
  const results = paper.results ?? [];
  const next = results.findIndex((a) => a.self_mark !== "saved");
  const review = useReview(results, paper.summary);
  const index = selected ?? (next >= 0 ? next : review.first);
  const a = results[index];
  const heading = useReviewHeading(index);
  const count = paper.items.length;
  return (
    <section className="study paper-exam">
      <h2>
        {worksheet
          ? c("Today's worksheet", "Heutiges Aufgabenblatt")
          : c("Paper exam", "Klausur auf Papier")}
      </h2>
      {!finished && <ExamTimer left={left} />}
      {!finished && left === 0 && (
        <p role="alert">
          {c(
            "Time is up. Put down your pen and finish.",
            "Die Zeit ist um. Lege den Stift weg und schließe ab.",
          )}
        </p>
      )}
      <div className="row">
        {finished && (
          <a target="_blank" rel="noopener" href={apiUrl(path + "/solutions/pdf")}>
            {c("Print solutions", "Lösungen drucken")}
          </a>
        )}
        <a target="_blank" rel="noopener" href={apiUrl(path + "/pdf")}>
          {worksheet
            ? c("Print worksheet", "Aufgabenblatt drucken")
            : c("Print exam", "Aufgaben drucken")}
        </a>
        <a target="_blank" rel="noopener" href={apiUrl(path + "/pdf?format=html")}>
          {c("Open printable page", "Druckansicht öffnen")}
        </a>
      </div>
      {!finished ? (
        <div className="study">
          <p>
            {count} {count === 1 ? c("question", "Aufgabe") : c("questions", "Aufgaben")}.{" "}
            {waiting
              ? c(
                  "Print first. Start the timer when you are ready to write.",
                  "Drucke zuerst die Aufgaben. Starte die Uhr, wenn du bereit bist.",
                )
              : c(
                  "Write your answers by hand. Finishing is final and unlocks the separate solutions.",
                  "Schreibe deine Antworten von Hand. Der Abschluss ist endgültig und gibt die separaten Lösungen frei.",
                )}
          </p>
          {waiting ? (
            <button
              className="primary-button"
              disabled={start.isPending}
              onClick={() => start.mutate()}
            >
              {c("Start writing", "Schreiben starten")}
            </button>
          ) : (
            <>
              <details>
                <summary>
                  {c("Rate confidence (optional)", "Sicherheit einschätzen (optional)")}
                </summary>
                <Confidence
                  items={paper.items}
                  disabled={finish.isPending}
                  ratings={ratings}
                  setRatings={setRatings}
                />
              </details>
              <button
                className="primary-button"
                disabled={finish.isPending}
                onClick={() => finish.mutate()}
              >
                {c("I finished", "Ich bin fertig")}
              </button>
            </>
          )}
          <Problem error={start.error ?? finish.error} />
        </div>
      ) : a ? (
        <div className="study-spread">
          <div className="study">
            <p>
              {c(
                "Tick only the ideas you wrote down. Self-grades guide scheduling.",
                "Markiere nur aufgeschriebene Gedanken. Die Selbstbewertung steuert die Planung.",
              )}
            </p>
            {next === -1 && !results.some((x) => x.grade?.withheld) && (
              <SetTotal summary={paper.summary} />
            )}
            <PaperQuestion
              heading={heading}
              reviewAction={review.rows[index].action}
              key={a.attempt_id}
              editingRef={editingRef}
              a={a}
              number={index + 1}
              path={path + "/items/" + id(a.item.id)}
              agree={
                !paper.summary?.withheld
                  ? paper.summary?.agreement.find((row) => row.item_id === a.item.id)?.agree
                  : null
              }
              go={go}
              refresh={async () => {
                select(index);
                return refresh();
              }}
            />
            {a.self_mark === "saved" && next !== -1 && (
              <button className="primary-button" onClick={() => jump(next)}>
                {c("Next unmarked question", "Nächste unbewertete Aufgabe")}
              </button>
            )}
          </div>
          <ReviewNavigation
            review={review}
            go={
              worksheet
                ? undefined
                : (route) => {
                    if (canLeave()) go(route);
                  }
            }
            cid={paper.course_id}
            results={results}
            index={index}
            select={jump}
            paper
          />
        </div>
      ) : (
        <p role="alert">{c("Missing exam results.", "Prüfungsergebnisse fehlen.")}</p>
      )}
      <Problem error={error} retry={refresh} />
    </section>
  );
}
