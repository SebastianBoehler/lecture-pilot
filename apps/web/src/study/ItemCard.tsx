import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useVersionUpdateActivity } from "../shell/VersionUpdateBoundary";
import type { Go } from "../shell/appRoute";
import { attemptPath, multipart, write } from "./api";
import { useRead } from "./query";
import { useCopy, Loading, Problem } from "./ui";
import { AnswerEditor, emptyDraft, hasAnswer, Stem, Text } from "./AnswerEditor";
import { levels, type Attempt, type Draft, type Help, type HelpLevel } from "./attemptTypes";
import { Tutor, Consent } from "./Tutor";
import { Feedback, Submitted } from "./Feedback";

export default function ItemCard({ cid, aid, go }: { cid: string; aid: string; go: Go }) {
  const c = useCopy();
  const path = attemptPath(cid, aid);
  const query = useRead<Attempt>(path);
  const client = useQueryClient();
  const [asking, setAsking] = useState(false);
  const action = useMutation({
    mutationFn: ({
      step,
      body,
    }: {
      step: "answer" | "confidence" | "reveal" | "self-mark";
      body?: FormData | { confidence: number } | { criteria_met: string[] };
    }) => write<Attempt>(path + "/" + step, body),
    onSuccess: (a) => {
      client.setQueryData([path], a);
    },
  });
  const a = query.data;
  if (!a) return <Loading query={query} />;
  const issued = a.stage === "issued";
  const feedback = !issued && a.stage !== "committed" && a.stage !== "rated";
  return (
    <article className="study item">
      <Stem item={a.item} />
      {a.help_used.length > 0 && <strong>{c("Assisted practice", "Unterstützte Übung")}</strong>}
      {issued ? (
        <ResponseForm
          attempt={a}
          path={path}
          disabled={action.isPending || asking}
          commit={(body) => action.mutate({ step: "answer", body })}
        />
      ) : (
        a.answer && <Submitted item={a.item} answer={a.answer} />
      )}
      {a.stage === "committed" && (
        <fieldset disabled={action.isPending}>
          <legend>{c("How confident are you?", "Wie sicher bist du?")}</legend>
          <div className="row">
            <small>{c("Guessing", "Geraten")}</small>
            {[1, 2, 3, 4].map((confidence) => (
              <button
                key={confidence}
                onClick={() => action.mutate({ step: "confidence", body: { confidence } })}
              >
                {confidence}
              </button>
            ))}
            <small>{c("Very sure", "Sehr sicher")}</small>
          </div>
        </fieldset>
      )}
      {a.confidence && (
        <p>
          {c("Confidence", "Sicherheit")} · {a.confidence}/4
        </p>
      )}
      {a.stage === "rated" && (
        <button
          className="primary-button"
          disabled={action.isPending}
          onClick={() => action.mutate({ step: "reveal" })}
        >
          {c("Reveal solution", "Lösung anzeigen")}
        </button>
      )}
      {feedback && (
        <Feedback
          attempt={a}
          path={path}
          pending={action.isPending}
          mark={(criteria_met) => action.mutateAsync({ step: "self-mark", body: { criteria_met } })}
        />
      )}
      <Problem error={action.error} retry={action.error ? query.refetch : undefined} />
      {(issued || feedback) && !action.isPending && (
        <Tutor
          cid={cid}
          aid={aid}
          assisted={issued}
          onAssisted={() => void query.refetch()}
          onBusy={setAsking}
        />
      )}
      {feedback && (
        <button onClick={() => go({ view: "course", courseId: cid, tab: "today" })}>
          {c("Return to plan", "Zurück zum Plan")}
        </button>
      )}
    </article>
  );
}
function ResponseForm({
  attempt: a,
  path,
  disabled,
  commit,
}: {
  attempt: Attempt;
  path: string;
  disabled: boolean;
  commit: (data: FormData) => void;
}) {
  const c = useCopy();
  const [draft, setDraft] = useState(() => emptyDraft(a.item));
  const [confirm, setConfirm] = useState(false);
  const [hints, setHints] = useState<Help[]>([]);
  const hint = useMutation({
    mutationFn: (level: HelpLevel) => write<Help>(path + "/help", { level }),
    onSuccess: (h) => {
      setHints([...hints, h]);
      setConfirm(false);
    },
  });
  const next = levels.find((l) => !a.help_used.includes(l) && !hints.some((h) => h.level === l));
  const labels = {
    prompt: c("Get a hint", "Hinweis erhalten"),
    cue: c("Show cue", "Denkanstoß anzeigen"),
    sibling_worked_example: c("Related worked example", "Ähnliches Lösungsbeispiel"),
    worked_step: c("Show worked step", "Lösungsschritt zeigen"),
  };
  useVersionUpdateActivity(hasAnswer(draft) || disabled);
  function submit(answer: Draft) {
    commit(multipart(answer, a.attempt_id));
  }
  return (
    <fieldset disabled={disabled || hint.isPending}>
      <AnswerEditor item={a.item} draft={draft} onChange={setDraft} />
      <div className="row">
        <button
          className="primary-button"
          disabled={!hasAnswer(draft)}
          onClick={() => submit(draft)}
        >
          {c("Commit answer", "Antwort abgeben")}
        </button>
        <button onClick={() => submit({ images: [], could_not_start: true })}>
          {c("I can't start", "Ich finde keinen Ansatz")}
        </button>
        {next && !confirm && <button onClick={() => setConfirm(true)}>{labels[next]}</button>}
      </div>
      {confirm && next && (
        <>
          <Consent accept={() => hint.mutate(next)} />
          <button onClick={() => setConfirm(false)}>{c("Cancel", "Abbrechen")}</button>
        </>
      )}
      {hints.map((h) => (
        <div key={h.level}>
          <strong>{c("Assisted practice", "Unterstützte Übung")}</strong>
          <Text text={h.content_markdown} />
        </div>
      ))}
      <Problem error={hint.error} />
    </fieldset>
  );
}
