import { useConfidenceLabels } from "./Confidence";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState, useRef, useEffect } from "react";
import { ResponseForm } from "./ResponseForm";
import type { Go } from "../shell/appRoute";
import { attemptPath, write } from "./api";
import { hasApiCode } from "../shared/apiRequest";
import { useConfidenceGate, useRead } from "./query";
import { useCopy, Loading, Problem } from "./ui";
import { Stem } from "./AnswerEditor";
import type { Attempt } from "./attemptTypes";
import { Conversation } from "./Session";
import { registerTarget } from "./canvasTargets";
import { Sources } from "./Tutor";
import { Feedback, Submitted } from "./Feedback";
import { clearDraft } from "./drafts";
import { useExams } from "./MockGate";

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
    onError: useConfidenceGate(path),
    mutationFn: ({
      step,
      body,
    }: {
      step: "answer" | "confidence" | "reveal" | "self-mark";
      body?: FormData | { confidence: number } | { criteria_met: string[] } | { skip: true };
    }) => write<Attempt>(path + "/" + step, body),
    onSuccess: (a) => {
      client.setQueryData([path], a);
    },
  });
  const a = query.data;
  const committed = !!a && a.stage !== "issued";
  useEffect(() => {
    if (committed) clearDraft(path);
  }, [path, committed]);
  const article = useRef<HTMLElement>(null);
  useEffect(() => {
    article.current?.querySelector<HTMLElement>("[data-stage-focus]")?.focus();
  }, [a?.stage]);
  const confidenceLabels = useConfidenceLabels();
  if (!a) return <Loading query={query} />;
  if (a.stage === "issued" && (a.mock_id || a.worksheet_id)) {
    const target = a.worksheet_id
      ? { view: "worksheet" as const, worksheetId: a.worksheet_id }
      : { view: "mock" as const, courseId: cid, mockId: a.mock_id! };
    return (
      <p className="study" role="status">
        {a.worksheet_id
          ? c(
              "This question belongs to your open worksheet.",
              "Diese Aufgabe gehört zu deinem offenen Aufgabenblatt.",
            )
          : c(
              "This question belongs to your open exam.",
              "Diese Aufgabe gehört zu deiner laufenden Prüfung.",
            )}
        <button onClick={() => go(target)}>{c("Resume", "Fortsetzen")}</button>
      </p>
    );
  }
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
  const step = issued
    ? 0
    : a.stage === "committed"
      ? 1
      : a.stage === "rated"
        ? 2
        : a.self_mark === "pending"
          ? 3
          : 4;
  const question = (
    <div ref={registerTarget("item", a.item.id)}>
      <Stem item={a.item} />
    </div>
  );
  const answer = a.answer && <Submitted item={a.item} answer={a.answer} />;
  return (
    <article className="study item" ref={article}>
      <Problem error={query.error} retry={query.refetch} />
      <ol className="attempt-steps" aria-label={c("Practice steps", "Übungsschritte")}>
        {[
          c("Answer", "Antwort"),
          c("Rate", "Sicherheit"),
          c("Reveal", "Lösung"),
          c("Check", "Prüfen"),
          c("Result", "Ergebnis"),
        ].map((label, i) => (
          <li key={label} aria-current={step === i ? "step" : undefined}>
            {label}
          </li>
        ))}
      </ol>
      {issued ? (
        question
      ) : (
        <details>
          <summary>
            {step === 4
              ? c("Review question and answer", "Aufgabe und Antwort ansehen")
              : c("Review question", "Aufgabe ansehen")}
          </summary>
          {question}
          {step === 4 && answer}
        </details>
      )}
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
      <Problem error={gate.query.error} retry={gate.query.refetch} />
      {issued ? (
        <ResponseForm
          attempt={a}
          path={path}
          helpAllowed={gate.available}
          disabled={action.isPending || asking}
          commit={(body) => action.mutate({ step: "answer", body })}
        />
      ) : (
        step !== 4 && answer
      )}
      {a.stage === "committed" && (
        <fieldset className="rate-answer" disabled={action.isPending}>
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
      {step === 2 && a.confidence && (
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
        error={hasApiCode(action.error, 409, "confidence_required") ? null : action.error}
        retry={() => {
          action.reset();
          void query.refetch();
        }}
      />
      {feedback && a.reveal && <Sources sources={a.item.anchors} />}
      <Conversation
        title={
          issued
            ? c("This question · help counts as assisted", "Diese Aufgabe · Hilfe wird vermerkt")
            : c("This answer", "Diese Antwort")
        }
        blocked={
          !gate.available
            ? c(
                "Tutor unavailable while exam access is checked or restricted.",
                "Tutor während der Prüfungsbeschränkung oder Prüfung des Zugriffs nicht verfügbar.",
              )
            : !visible
              ? c(
                  "Rate your confidence and reveal the solution first.",
                  "Gib zuerst deine Sicherheit an und zeige die Lösung an.",
                )
              : undefined
        }
        cid={cid}
        scope={{ attempt_id: aid }}
        showSources={feedback && !!a.reveal}
        assisted={issued}
        go={go}
        disabled={!visible || action.isPending}
        onAssisted={() => void query.refetch()}
        onBusy={setAsking}
      />
    </article>
  );
}
