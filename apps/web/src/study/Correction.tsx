import { useConfidenceGate } from "./query";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { write } from "./api";
import type { Attempt, Correction, Help } from "./attemptTypes";
import { Problem, useCopy } from "./ui";
import { MultipleChoice, emptyDraft, Text } from "./AnswerEditor";

export function Revise({
  attempt: a,
  path,
  helpAllowed,
}: {
  attempt: Attempt;
  path: string;
  helpAllowed: boolean;
}) {
  const c = useCopy();
  const [markdown, setMarkdown] = useState("");
  const [draft, change] = useState(emptyDraft);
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
          {a.correction.success === false && helpAllowed && (
            <fieldset className="row" disabled={help.isPending}>
              <button onClick={() => help.mutate("worked_step")}>
                {c("Show worked step", "Lösungsschritt zeigen")}
              </button>
              <button onClick={() => help.mutate("sibling_worked_example")}>
                {c("Related worked example", "Ähnliches Lösungsbeispiel")}
              </button>
              <Problem error={help.error} />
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
            <textarea value={markdown} onChange={(e) => setMarkdown(e.target.value)} />
          </label>
          <button
            className="primary-button"
            disabled={!markdown.trim() || (wrongChoice && draft.choice !== correct)}
            onClick={() => correction.mutate()}
          >
            {c("Check correction", "Korrektur prüfen")}
          </button>
          <Problem error={correction.error} />
        </fieldset>
      )}
    </>
  );
}
