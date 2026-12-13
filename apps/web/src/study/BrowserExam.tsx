import { QuestionJump } from "./QuestionJump";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useVersionUpdateActivity } from "../shell/VersionUpdateBoundary";
import { apiRequest } from "../shared/apiRequest";
import { apiUrl } from "../shared/api";
import { write } from "./api";
import { Problem, useCopy } from "./ui";
import { AnswerEditor, Stem } from "./AnswerEditor";
import { ExamTimer, useSeconds, deadlineReached } from "./ExamTimer";
import { Confidence } from "./Confidence";
import { useExamAnswers } from "./useExamAnswers";
import type { ExamSet } from "./attemptTypes";

export function BrowserExam({
  path,
  mock,
  report,
  waitForSubmission,
  worksheet,
}: {
  path: string;
  mock: ExamSet;
  report: (questions: number[]) => void;
  waitForSubmission: () => void;
  worksheet?: boolean;
}) {
  const c = useCopy();
  const client = useQueryClient();
  const answers = useExamAnswers(path, mock);
  const [index, select] = useState(0);
  const [reviewing, review] = useState(false);
  const [ratings, setRatings] = useState<Record<string, number>>({});
  const left = useSeconds(mock);
  const expired = left === 0;
  const tried = useRef(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const item = mock.items[index],
    key = item.id;
  const work = answers.all[key];
  const dirty = Object.values(answers.all).some((x) => x.ink);
  const unanswered = mock.items.flatMap((entry, i) => (answers.answered(entry.id) ? [] : [i + 1]));
  const send = useMutation({
    mutationFn: async (automatic: boolean) => {
      const missing = await answers.settle();
      if (automatic) {
        const current = await apiRequest<ExamSet>(path, "HTTP");
        if (current.submitted_at || !deadlineReached(current)) return current;
      } else {
        const warning = missing.length
          ? c("Unsaved questions: ", "Ungespeicherte Aufgaben: ") +
            missing.join(", ") +
            ". " +
            c("Submit the last saved work instead?", "Zuletzt gespeicherten Stand abgeben?")
          : worksheet
            ? c(
                "Hand in the worksheet? You cannot edit answers afterwards.",
                "Aufgabenblatt abgeben? Danach sind keine Änderungen möglich.",
              )
            : c(
                "Submit exam? You cannot edit answers afterwards.",
                "Klausur abgeben? Danach sind keine Änderungen möglich.",
              );
        if (!window.confirm(warning)) return;
      }
      report(missing);
      return write<ExamSet>(path + "/submit", { confidence: ratings });
    },
    onError: () => {
      if (expired) waitForSubmission();
      else void client.invalidateQueries({ queryKey: [path], exact: true });
    },
    onSuccess: (m) => {
      if (!m) return;
      client.setQueryData([path], m);
      if (!m.submitted_at && deadlineReached(m)) waitForSubmission();
    },
  });
  useVersionUpdateActivity(true);
  const { mutate, isPending } = send;
  useEffect(() => {
    if (!expired) tried.current = false;
    else if (!tried.current && !isPending) {
      tried.current = true;
      mutate(true);
    }
  }, [expired, isPending, mutate]);
  useEffect(() => {
    if (!reviewing) heading.current?.focus();
  }, [index, reviewing]);
  function move(i: number) {
    select(i);
    review(false);
  }
  const label = (i: number) => c("Question ", "Aufgabe ") + (i + 1);
  function state(id: string) {
    const row = answers.all[id];
    if (row.ink) return c("Unattached", "Nicht angehängt");
    if (row.status === "failed") return c("Unsaved", "Ungespeichert");
    if (row.status === "saving") return c("Saving…", "Speichert…");
    return answers.answered(id) ? c("Saved", "Gespeichert") : c("Unanswered", "Offen");
  }
  return (
    <div className="study exam-session">
      <div className="exam-clock row">
        <strong>
          {reviewing
            ? c("Review answers", "Antworten prüfen")
            : label(index) + c(" of ", " von ") + mock.items.length}
        </strong>
        <ExamTimer left={left} />
      </div>
      <div className="study-spread">
        <div className="study">
          <div hidden={reviewing}>
            <section key={key} className="exam-answer">
              <h2 className="visually-hidden" ref={heading} tabIndex={-1}>
                {label(index)}
              </h2>
              <div className="question-info">
                {item.points != null && (
                  <span className="question-points">
                    {item.points} {c("points", "Punkte")}
                  </span>
                )}
                <div role="status">{state(key)}</div>
              </div>
              <Stem item={item} />
              <fieldset disabled={expired || isPending || reviewing}>
                {work.keep.map((url) => (
                  <div key={url} className="row">
                    <img
                      className="answer-photo"
                      src={apiUrl(url)}
                      alt={c("Saved page", "Gespeicherte Seite")}
                    />
                    <button
                      onClick={() =>
                        answers.edit(
                          key,
                          work.draft,
                          work.keep.filter((x) => x !== url),
                        )
                      }
                    >
                      {c("Remove saved photo", "Gespeichertes Foto entfernen")}
                    </button>
                  </div>
                ))}
                <AnswerEditor
                  item={item}
                  draftKey={answers.draftKey(key)}
                  draft={work.draft}
                  onChange={(draft) => answers.edit(key, draft)}
                  onInk={(ink) => answers.ink(key, ink)}
                />
              </fieldset>
              <Problem
                error={work.error}
                retry={
                  expired || isPending || reviewing
                    ? undefined
                    : () => answers.edit(key, work.draft)
                }
              />
            </section>
          </div>
          {dirty && (
            <p role="alert">
              {c(
                "Attach or clear your handwriting. Only attached pages are saved.",
                "Hänge deine Handschrift an oder lösche sie. Nur angehängte Seiten werden gespeichert.",
              )}
            </p>
          )}
          {reviewing && !expired ? (
            <>
              <button disabled={isPending} onClick={() => review(false)}>
                {c("Back to answers", "Zurück zu den Antworten")}
              </button>
              {unanswered.length > 0 && (
                <p>
                  {c("Unanswered questions", "Offene Aufgaben")} · {unanswered.join(", ")}
                </p>
              )}
              <Confidence
                items={mock.items}
                disabled={isPending}
                ratings={ratings}
                setRatings={setRatings}
                submit={() => mutate(false)}
                worksheet={worksheet}
              />
            </>
          ) : (
            <div className="row exam-actions">
              {index > 0 && (
                <button onClick={() => move(index - 1)}>{c("Previous", "Zurück")}</button>
              )}
              {index < mock.items.length - 1 && (
                <button className="primary-button" onClick={() => move(index + 1)}>
                  {c("Next question", "Nächste Aufgabe")}
                </button>
              )}
              <button
                className={index === mock.items.length - 1 ? "primary-button" : "secondary-button"}
                disabled={isPending || dirty || expired}
                onClick={() => review(true)}
              >
                {c("Review & finish", "Prüfen und abschließen")}
              </button>
            </div>
          )}
          <Problem error={send.error} />
        </div>
        <aside className="study study-margin">
          <h2>
            {worksheet
              ? c("Today's worksheet", "Heutiges Aufgabenblatt")
              : c("Practice exam", "Probeklausur")}
          </h2>
          <QuestionJump
            statuses={mock.items.map((entry) => state(entry.id))}
            disabled={isPending}
            label={c("Questions", "Aufgaben")}
            index={reviewing ? undefined : index}
            select={move}
          />
          {mock.timed && (
            <p>
              {c(
                "Time keeps running if you leave. When time runs out, your last saved answers are submitted.",
                "Die Uhr läuft weiter, wenn du die Prüfung verlässt. Bei Ablauf werden die zuletzt gespeicherten Antworten abgegeben.",
              )}
            </p>
          )}
        </aside>
      </div>
    </div>
  );
}
