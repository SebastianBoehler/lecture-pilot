import { useConfidenceGate } from "./query";
import { useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { write } from "./api";
import type { Attempt, Correction, Help } from "./attemptTypes";
import { Problem, useCopy } from "./ui";
import { ApiRequestError } from "../shared/apiRequest";
import { MultipleChoice, emptyDraft, Text } from "./AnswerEditor";

export function Revise({
  attempt: a,
  path,
  helpAllowed,
  openLesson,
}: {
  attempt: Attempt;
  path: string;
  helpAllowed: boolean;
  /** Opens this topic's lesson: the recovery when no worked help exists. */
  openLesson?: () => void;
}) {
  const c = useCopy();
  const [markdown, setMarkdown] = useState("");
  const [draft, change] = useState(emptyDraft);
  const hint = useId();
  const client = useQueryClient();
  const correct = a.reveal?.correct_choice;
  const wrongChoice = !!correct && !!a.answer?.choice && a.answer.choice !== correct;
  const correction = useMutation({
    mutationFn: () => write<Correction>(path + "/correction", { markdown, choice: draft.choice }),
    onSuccess: (result) =>
      client.setQueryData<Attempt>(
        [path],
        (v) => v && { ...v, correction: { markdown, choice: draft.choice, ...result } },
      ),
  });
  const help = useMutation({
    onError: useConfidenceGate(path),
    mutationFn: (level: "worked_step" | "sibling_worked_example") =>
      write<Help>(path + "/help", { level }),
    onSuccess: (h) =>
      client.setQueryData<Attempt>([path], (v) => v && { ...v, help: [...v.help, h] }),
  });
  return (
    <>
      {a.correction && (
        <>
          <h3>{c("Your correction", "Deine Korrektur")}</h3>
          <Text text={a.correction.markdown} />
          {a.correction.feedback_markdown && <Text text={a.correction.feedback_markdown} />}
          {a.correction.success != null && (
            <p>
              {a.correction.success
                ? c("Corrected", "Korrigiert")
                : c("Still incorrect", "Noch fehlerhaft")}
            </p>
          )}
          {a.correction.success !== true && helpAllowed && (
            <fieldset className="row" disabled={help.isPending}>
              {a.worked_help_available ? (
                <>
                  <button onClick={() => help.mutate("worked_step")}>
                    {c("Show worked step", "Lösungsschritt zeigen")}
                  </button>
                  <button onClick={() => help.mutate("sibling_worked_example")}>
                    {c("Related worked example", "Ähnliches Lösungsbeispiel")}
                  </button>
                </>
              ) : (
                <>
                  <p>
                    {c(
                      "There is no similar worked problem for this question yet. Read the lesson on this topic or ask the tutor about this step.",
                      "Zu dieser Aufgabe gibt es noch kein ähnliches Lösungsbeispiel. Lies die Lektion zum Thema oder frag den Tutor nach diesem Schritt.",
                    )}
                  </p>
                  {openLesson && (
                    <button onClick={openLesson}>{c("Open the lesson", "Lektion öffnen")}</button>
                  )}
                </>
              )}
              <Failure error={help.error} />
              {a.help
                .filter((h) => !h.before_commit)
                .map((h, i) => (
                  <Text key={i} text={h.content_markdown} />
                ))}
            </fieldset>
          )}
        </>
      )}
      {!a.correction && (
        <fieldset disabled={correction.isPending}>
          {wrongChoice && (
            <>
              <legend>{c("Choose the correct answer", "Wähle die richtige Antwort")}</legend>
              <MultipleChoice
                item={a.item}
                draft={draft}
                change={(patch) => change({ ...draft, ...patch })}
              />
            </>
          )}
          <label>
            {wrongChoice
              ? c("Why was your choice wrong?", "Warum war deine Wahl falsch?")
              : c("Correct the first faulty step", "Korrigiere den ersten fehlerhaften Schritt")}
            <textarea
              value={markdown}
              onChange={(e) => setMarkdown(e.target.value)}
              aria-describedby={wrongChoice ? undefined : hint}
            />
          </label>
          {!wrongChoice && (
            // The box takes text only, so a sketch is corrected as a described construction.
            <small id={hint}>
              {c(
                "For a sketch, describe in words what you would draw.",
                "Bei einer Skizze: Beschreib in Worten, was du zeichnen würdest.",
              )}
            </small>
          )}
          <button
            className="primary-button"
            disabled={!markdown.trim() || (wrongChoice && draft.choice !== correct)}
            onClick={() => correction.mutate()}
          >
            {c("Check correction", "Korrektur prüfen")}
          </button>
          <Failure error={correction.error} />
        </fieldset>
      )}
    </>
  );
}

/** Correction and worked-help failures in the UI language, never the server's English. */
function Failure({ error }: { error: Error | null }) {
  const c = useCopy();
  if (!(error instanceof ApiRequestError)) return <Problem error={error} />;
  const text =
    error.status === 404
      ? c(
          "This help is not available for this question.",
          "Diese Hilfe gibt es für diese Aufgabe nicht.",
        )
      : error.status === 422
        ? c(
            "Write the corrected step. For a wrong choice, pick the right option and say why in one line.",
            "Schreib den korrigierten Schritt. Bei einer falschen Wahl: richtige Option wählen und in einem Satz begründen.",
          )
        : error.status === 409
          ? c(
              "This answer changed in another tab. Reload the page to continue.",
              "Diese Antwort wurde in einem anderen Tab geändert. Lade die Seite neu, um weiterzumachen.",
            )
          : c(
              "The check could not run. Try again.",
              "Die Prüfung konnte nicht laufen. Versuch es erneut.",
            );
  return (
    <p className="form-error" role="alert">
      {text}
    </p>
  );
}
