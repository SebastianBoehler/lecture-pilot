import { useConfidenceLabels } from "./Confidence";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, useRef, useEffect } from "react";
import { useVersionUpdateActivity } from "../shell/VersionUpdateBoundary";
import type { Go } from "../shell/appRoute";
import { attemptPath, multipart, write } from "./api";
import { useRead } from "./query";
import { useCopy, Loading, Problem } from "./ui";
import { AnswerEditor, hasAnswer, Stem, Text } from "./AnswerEditor";
import { levels, type Attempt, type Help, type HelpLevel } from "./attemptTypes";
import { Tutor, Consent } from "./Tutor";
import { Feedback, Submitted } from "./Feedback";
import { clearDraft, useDraft } from "./drafts";
import { MockGate, useExams } from "./MockGate";

export default function ItemCard({
  cid,
  aid,
  go,
  lesson,
}: {
  cid: string;
  aid: string;
  go: Go;
  lesson?: string;
}) {
  const c = useCopy();
  const path = attemptPath(cid, aid);
  const query = useRead<Attempt>(path);
  const gate = useExams(cid);
  const client = useQueryClient();
  const [asking, setAsking] = useState(false);
  const action = useMutation({
    mutationFn: ({
      step,
      body,
    }: {
      step: "answer" | "confidence" | "reveal" | "self-mark";
      body?: FormData | { confidence: number } | { criteria_met: string[] } | { skip: true };
    }) => write<Attempt>(path + "/" + step, body),
    onSuccess: (a, { step }) => {
      if (step === "answer") clearDraft(path);
      client.setQueryData([path], a);
    },
  });
  const a = query.data;
  const article = useRef<HTMLElement>(null);
  useEffect(() => {
    article.current?.querySelector<HTMLElement>("[data-stage-focus]")?.focus();
  }, [a?.stage]);
  const confidenceLabels = useConfidenceLabels();
  if (!a) return <Loading query={query} />;
  if (lesson && a.mode !== "lesson")
    return (
      <p role="alert">
        {c(
          "This attempt belongs to independent practice. Return to Today to finish it outside the lesson.",
          "Dieser Versuch gehört zur selbstständigen Übung. Schließe ihn über Heute außerhalb der Lektion ab.",
        )}
      </p>
    );
  const issued = a.stage === "issued";
  const feedback = !issued && a.stage !== "committed" && a.stage !== "rated";
  const supported = a.mode === "lesson";
  const visible = gate.available && (issued || feedback);
  return (
    <article className="study item" ref={article}>
      <Stem item={a.item} />
      {supported ? (
        <strong>
          {c(
            "Supported practice · lesson checks cannot earn independent credit",
            "Unterstützte Übung · kein selbstständiger Nachweis in der Lektion",
          )}
        </strong>
      ) : (
        a.assisted && <strong>{c("Assisted practice", "Unterstützte Übung")}</strong>
      )}
      {!gate.available && <MockGate cid={cid} go={go} gate={gate} />}
      {issued ? (
        <ResponseForm
          attempt={a}
          path={path}
          helpAllowed={gate.available}
          disabled={action.isPending || asking}
          commit={(body) => action.mutate({ step: "answer", body })}
        />
      ) : (
        a.answer && <Submitted item={a.item} answer={a.answer} />
      )}
      {a.stage === "committed" && (
        <fieldset disabled={action.isPending}>
          <legend tabIndex={-1} data-stage-focus>
            {c("How confident are you?", "Wie sicher bist du?")}
          </legend>
          <div className="row">
            {confidenceLabels.map((label, i) => (
              <button
                key={i}
                onClick={() => action.mutate({ step: "confidence", body: { confidence: i + 1 } })}
              >
                {i + 1} · {label}
              </button>
            ))}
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
          data-stage-focus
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
          helpAllowed={gate.available}
          mark={(ids) =>
            action.mutate({ step: "self-mark", body: ids ? { criteria_met: ids } : { skip: true } })
          }
          finish={
            <button
              onClick={() => {
                if (lesson) return go({ view: "lesson", courseId: cid, conceptId: lesson }, true);
                if (a.worksheet_id) return go({ view: "worksheet", worksheetId: a.worksheet_id });
                if (a.mock_id) return go({ view: "mock", courseId: cid, mockId: a.mock_id });
                go({ view: "course", courseId: cid, tab: "today" });
              }}
            >
              {lesson
                ? c("Return to lesson", "Zurück zur Lektion")
                : a.worksheet_id
                  ? c("Return to worksheet", "Zurück zum Aufgabenblatt")
                  : a.mock_id
                    ? c("Return to exam", "Zurück zur Prüfung")
                    : c("Return to plan", "Zurück zum Plan")}
            </button>
          }
        />
      )}
      <Problem
        error={action.error}
        retry={() => {
          action.reset();
          void query.refetch();
        }}
      />
      <div hidden={!visible}>
        <Tutor
          cid={cid}
          aid={aid}
          assisted={issued}
          disabled={!visible || action.isPending}
          onAssisted={() => void query.refetch()}
          onBusy={setAsking}
        />
      </div>
    </article>
  );
}
function ResponseForm({
  attempt: a,
  path,
  disabled,
  helpAllowed,
  commit,
}: {
  attempt: Attempt;
  path: string;
  disabled: boolean;
  helpAllowed: boolean;
  commit: (data: FormData) => void;
}) {
  const c = useCopy();
  const { current: draft, change, ink, onInk, key, loading, error } = useDraft(path);
  const [confirm, setConfirm] = useState<"hint" | "skip" | null>(null);
  const client = useQueryClient();
  const hint = useMutation({
    mutationFn: (level: HelpLevel) => write<Help>(path + "/help", { level }),
    onSuccess: (h) => {
      client.setQueryData([path], {
        ...a,
        assisted: true,
        help: [...a.help, h],
        help_used: [...a.help_used, h.level],
      });
      setConfirm(null);
    },
  });
  const next = levels.find((l) => !a.help_used.includes(l));
  const labels = {
    prompt: c("Get a hint", "Hinweis erhalten"),
    cue: c("Show cue", "Denkanstoß anzeigen"),
    sibling_worked_example: c("Related worked example", "Ähnliches Lösungsbeispiel"),
    worked_step: c("Show worked step", "Lösungsschritt zeigen"),
  };
  useVersionUpdateActivity(hasAnswer(draft) || disabled || ink);
  return (
    <fieldset disabled={disabled || hint.isPending || loading}>
      <AnswerEditor
        item={a.item}
        variant={a.variant}
        draft={draft}
        onChange={change}
        draftKey={key}
        onInk={onInk}
      />
      {error && <p role="alert">{error}</p>}
      {ink && (
        <p role="status">
          {c(
            "Attach or clear your handwriting before committing.",
            "Hänge vor der Abgabe deine Handschrift an oder lösche sie.",
          )}
        </p>
      )}
      <div className="row">
        <button
          className="primary-button"
          disabled={!hasAnswer(draft) || ink}
          onClick={() => commit(multipart(draft, a.attempt_id))}
        >
          {c("Commit answer", "Antwort abgeben")}
        </button>
        {!confirm && (
          <button disabled={ink} onClick={() => setConfirm("skip")}>
            {c("I can't start", "Ich finde keinen Ansatz")}
          </button>
        )}
        {helpAllowed && next && !confirm && (
          <button onClick={() => setConfirm("hint")}>{labels[next]}</button>
        )}
      </div>
      {confirm && (
        <div className="row">
          {confirm === "skip" ? (
            <>
              {c(
                "Record that you couldn't start and discard this draft?",
                "Fehlenden Ansatz erfassen und Entwurf verwerfen?",
              )}
              <button
                disabled={ink}
                onClick={() =>
                  commit(multipart({ images: [], could_not_start: true }, a.attempt_id))
                }
              >
                {c("Confirm", "Bestätigen")}
              </button>
            </>
          ) : (
            helpAllowed && next && <Consent accept={() => hint.mutate(next)} />
          )}
          <button onClick={() => setConfirm(null)}>{c("Cancel", "Abbrechen")}</button>
        </div>
      )}
      {a.help.map((h, i) => (
        <Text key={i} text={h.content_markdown} />
      ))}
      <Problem error={hint.error} />
    </fieldset>
  );
}
