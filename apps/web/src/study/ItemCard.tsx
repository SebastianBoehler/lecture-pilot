import { useI18n } from "../i18n/i18n";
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
import { markContinue } from "./continueFlag";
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
  const { t } = useI18n();
  const path = attemptPath(cid, aid);
  const query = useRead<Attempt>(path);
  const gate = useExams(cid);
  const client = useQueryClient();
  const [asking, setAsking] = useState(false);
  const action = useMutation({
    onError: useConfidenceGate(path),
    mutationFn: async ({
      step,
      body,
    }: {
      step: "answer" | "confidence" | "reveal" | "self-mark";
      body?: FormData | { confidence: number } | { criteria_met: string[] } | { skip: true };
    }) => {
      const next = await write<Attempt>(path + "/" + step, body);
      // Confidence comes before feedback; once it is in, the solution follows without a click.
      if (next.stage !== "rated" || step === "self-mark" || step === "reveal") return next;
      client.setQueryData([path], next);
      return write<Attempt>(path + "/reveal");
    },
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
  // After the reveal the tutor offers the move this answer needs (it knows the evidence).
  const starters =
    !feedback || !a.reveal
      ? []
      : a.answer?.could_not_start
        ? [c("Walk me through the first step", "Erklär mir den ersten Schritt")]
        : a.grade && !a.grade.withheld && a.grade.named_error
          ? [c("Where did my answer go wrong?", "Wo lag mein Fehler?")]
          : [];
  const supported = a.mode === "lesson";
  const graded =
    feedback &&
    a.self_mark !== "pending" &&
    a.grade &&
    !a.grade.withheld &&
    (a.grade.status === "done" || (a.paper && a.grade.status === "none"));
  const visible = gate.available && (issued || !!graded);
  const step = issued
    ? 0
    : a.stage === "committed" || a.stage === "rated"
      ? 1
      : a.self_mark === "pending"
        ? 2
        : 3;
  const question = (
    <div className="question-panel" ref={registerTarget("item", a.item.id)}>
      <Stem item={a.item} />
    </div>
  );
  const answer = a.answer && <Submitted item={a.item} answer={a.answer} />;
  return (
    <article className="study item practice-card" ref={article}>
      <Problem error={query.error} retry={query.refetch} />
      <ol className="attempt-steps" aria-label={c("Practice steps", "Übungsschritte")}>
        {[
          c("Answer", "Antwort"),
          c("Rate", "Sicherheit"),
          c("Check", "Prüfen"),
          c("Result", "Ergebnis"),
        ].map((label, i) => (
          <li key={label} aria-current={step === i ? "step" : undefined}>
            {label}
          </li>
        ))}
      </ol>
      {question}
      {answer}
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
      {issued && (
        <ResponseForm
          attempt={a}
          path={path}
          helpAllowed={gate.available}
          disabled={action.isPending || asking}
          commit={(body) => action.mutate({ step: "answer", body })}
        />
      )}
      {a.stage === "committed" && (
        <fieldset
          className="rate-answer"
          disabled={action.isPending}
          onKeyDown={(event) => {
            const level = Number(event.key);
            if (!(level >= 1 && level <= 4) || event.metaKey || event.ctrlKey || event.altKey)
              return;
            if (action.isPending || event.repeat) return event.preventDefault(); // one rating
            event.preventDefault();
            action.mutate({ step: "confidence", body: { confidence: level } });
          }}
        >
          <legend tabIndex={-1} data-stage-focus>
            {c("How confident are you?", "Wie sicher bist du?")}
          </legend>
          <div className="row">
            {confidenceLabels.map((label, i) => (
              <button
                key={i}
                aria-keyshortcuts={String(i + 1)}
                onClick={() => action.mutate({ step: "confidence", body: { confidence: i + 1 } })}
              >
                {i + 1} · {label}
              </button>
            ))}
          </div>
        </fieldset>
      )}
      {a.stage === "rated" && a.confidence && (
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
          openLesson={
            lesson || !a.item.concept_ids[0]
              ? undefined
              : () => go({ view: "lesson", courseId: cid, conceptId: a.item.concept_ids[0] })
          }
          mark={(ids) =>
            action.mutate({ step: "self-mark", body: ids ? { criteria_met: ids } : { skip: true } })
          }
          finish={
            <button
              className="primary-button"
              onClick={() => {
                if (lesson) return go({ view: "lesson", courseId: cid, conceptId: lesson }, true);
                if (a.worksheet_id) return go({ view: "worksheet", worksheetId: a.worksheet_id });
                if (a.mock_id) return go({ view: "mock", courseId: cid, mockId: a.mock_id });
                markContinue(cid);
                go({ view: "course", courseId: cid, tab: "today" });
              }}
            >
              {lesson
                ? c("Return to lesson", "Zurück zur Lektion")
                : a.worksheet_id
                  ? c("Return to worksheet", "Zurück zum Aufgabenblatt")
                  : a.mock_id
                    ? c("Return to exam", "Zurück zur Prüfung")
                    : c("Next step", "Nächster Schritt")}
            </button>
          }
        />
      )}
      {hasApiCode(action.error, 409, "answer_committed_elsewhere") ? (
        <p className="form-error" role="alert">
          {c(
            "This answer was already submitted in another tab.",
            "Diese Antwort wurde schon in einem anderen Tab abgegeben.",
          )}{" "}
          <button
            className="secondary-button"
            onClick={() => {
              action.reset();
              void query.refetch();
            }}
          >
            {c("Load saved answer", "Gespeicherte Antwort laden")}
          </button>
        </p>
      ) : (
        <Problem
          error={hasApiCode(action.error, 409, "confidence_required") ? null : action.error}
          retry={() => {
            action.reset();
            void query.refetch();
          }}
        />
      )}
      {feedback && a.reveal && <Sources sources={a.item.anchors} />}
      <Conversation
        title={
          issued ? t("study.lock") + " " + t("study.assisted") : c("This answer", "Diese Antwort")
        }
        blocked={
          !gate.available
            ? c(
                "Tutor unavailable while exam access is checked or restricted.",
                "Tutor während der Prüfungsbeschränkung oder Prüfung des Zugriffs nicht verfügbar.",
              )
            : !visible
              ? t("study.lock")
              : undefined
        }
        cid={cid}
        scope={{ attempt_id: aid }}
        starters={starters}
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
