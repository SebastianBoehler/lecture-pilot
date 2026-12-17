import { highConfidence } from "./Confidence";
import { Verdicts } from "./Verdicts";
import { Reference, Checklist } from "./Rubric";
import { Revise } from "./Correction";
import { useEffect, useState, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiUrl } from "../shared/api";
import { write } from "./api";
import { useJob } from "./query";
import { Text, options } from "./AnswerEditor";
import { useCopy, Problem, Withheld } from "./ui";
import type { Item } from "./types";
import type { Answer, Attempt, Grade } from "./attemptTypes";

export function Submitted({ item, answer }: { item: Item; answer: Answer }) {
  const c = useCopy();
  return (
    <section className="line">
      <h3>{c("Your answer", "Deine Antwort")}</h3>
      {answer.could_not_start && <p>{c("I didn't know", "Wusste ich nicht")}</p>}
      {answer.markdown && <Text text={answer.markdown} />}
      {answer.numeric}
      {(answer.ordering ?? (answer.choice ? [answer.choice] : [])).map((id) => (
        <Text key={id} text={options(item).find((o) => o.id === id)?.text ?? id} />
      ))}
      {answer.images.map((url) => (
        <img
          key={url}
          className="answer-photo"
          src={apiUrl(url)}
          alt={c("Submitted page", "Abgegebene Seite")}
        />
      ))}
    </section>
  );
}

export function Feedback({
  path,
  attempt: a,
  pending,
  mark,
  finish,
  helpAllowed,
  openLesson,
}: {
  path: string;
  attempt: Attempt;
  pending: boolean;
  mark: (ids?: string[]) => void;
  finish: ReactNode;
  helpAllowed: boolean;
  openLesson?: () => void;
}) {
  const c = useCopy();
  const client = useQueryClient();
  const [met, setMet] = useState<string[]>(a.criteria_met ?? []);
  const saved = a.self_mark !== "pending";
  const gradePath = path + "/grade";
  const polling = saved && (!a.grade || a.grade.status === "pending" || a.grade.withheld);
  const query = useJob<Grade>(gradePath, (g) => !g.withheld && g.status === "pending", polling);
  const settled =
    polling &&
    query.data &&
    (query.data.withheld || query.data.status !== "pending") &&
    !query.isFetching;
  useEffect(() => {
    if (settled) void client.invalidateQueries({ queryKey: [path], exact: true });
  }, [settled, client, path]);
  function update(g: Grade) {
    client.setQueryData([gradePath], g);
    return client.invalidateQueries({ queryKey: [path], exact: true });
  }
  const regrade = useMutation({
    mutationFn: () => write<Grade>(path + "/regrade"),
    onSuccess: update,
  });
  const resolution = useMutation({
    mutationFn: (decision: "dispute" | "upheld" | "overturned" | "voided") =>
      decision === "dispute"
        ? write<Grade>(path + "/dispute")
        : write<Grade>(path + "/resolve", {
            resolution: decision,
            criteria_met: decision === "overturned" ? met : undefined,
          }),
    onSuccess: update,
  });
  const withheld = a.grade?.withheld || (polling && query.data?.withheld);
  const grade = a.grade?.withheld ? null : a.grade;
  const r = a.reveal;
  return (
    <>
      {saved && !withheld && grade?.status === "done" && (
        <GradeSummary grade={grade} confidence={a.confidence} />
      )}
      {r && (
        <section className="reference-panel">
          <Reference
            item={a.item}
            reveal={r}
            focus={!saved}
            marked={saved && !grade?.disputed}
            points={saved && !grade?.disputed && !grade?.verdicts?.length}
          />
          {(!saved || grade?.disputed) && (
            <fieldset disabled={pending || resolution.isPending}>
              <Checklist reveal={r} met={met} setMet={setMet} />
              {!saved && (
                <div className="row">
                  <button className="primary-button" onClick={() => mark(met)}>
                    {c("Save self-mark", "Selbsteinschätzung speichern")}
                  </button>
                  {!a.paper && (
                    <button onClick={() => mark()}>
                      {c("Skip self-mark", "Selbsteinschätzung überspringen")}
                    </button>
                  )}
                </div>
              )}
            </fieldset>
          )}
        </section>
      )}
      {withheld && <Withheld />}
      {polling && <Problem error={query.error} retry={query.refetch} />}
      {saved && !withheld && (
        <>
          {(!grade || grade.status === "pending") && !query.error && (
            <p role="status" tabIndex={-1} data-stage-focus>
              {c("Grading…", "Bewertung läuft…")}
            </p>
          )}
          {(grade?.status === "failed" || (grade?.status === "none" && !a.paper)) && (
            <>
              <p role="alert" tabIndex={-1} data-stage-focus>
                {grade.error ?? c("Grading failed.", "Bewertung fehlgeschlagen.")}
              </p>
              <button disabled={regrade.isPending} onClick={() => regrade.mutate()}>
                {c("Try grading again", "Erneut bewerten")}
              </button>
              <Problem error={regrade.error} />
              {/* The self-mark already decides the next step; a failed grade never traps. */}
              {a.correction_allowed && (
                <Revise path={path} attempt={a} helpAllowed={helpAllowed} openLesson={openLesson} />
              )}
              {(a.correction || !a.correction_allowed) && finish}
            </>
          )}
          {grade?.status === "none" && a.paper && (
            <>
              {a.correction_allowed && (
                <Revise path={path} attempt={a} helpAllowed={helpAllowed} openLesson={openLesson} />
              )}
              {(a.correction || !a.correction_allowed) && finish}
            </>
          )}
          {grade?.status === "done" && (
            <section className="line">
              <Verdicts grade={grade} reveal={r} />
              <fieldset disabled={resolution.isPending || pending} className="row">
                {grade.disputed ? (
                  <>
                    <button onClick={() => resolution.mutate("upheld")}>
                      {c("Uphold grade", "Bewertung bestätigen")}
                    </button>
                    <button onClick={() => resolution.mutate("overturned")}>
                      {c("Use checked criteria", "Markierte Kriterien übernehmen")}
                    </button>
                    <button
                      onClick={() => {
                        if (
                          window.confirm(
                            c(
                              "Void this grade and remove its credit?",
                              "Bewertung und Nachweis verwerfen?",
                            ),
                          )
                        )
                          resolution.mutate("voided");
                      }}
                    >
                      {c("Void grade", "Bewertung verwerfen")}
                    </button>
                  </>
                ) : (
                  grade.dispute_allowed && (
                    <button onClick={() => resolution.mutate("dispute")}>
                      {c("Dispute grade", "Bewertung anfechten")}
                    </button>
                  )
                )}
              </fieldset>
              <Problem error={resolution.error} />
              {!grade.disputed && (a.correction_allowed || a.correction) && (
                <Revise path={path} attempt={a} helpAllowed={helpAllowed} openLesson={openLesson} />
              )}
              {!grade.disputed && (a.correction || !a.correction_allowed) && finish}
            </section>
          )}
        </>
      )}
    </>
  );
}
export function GradeSummary({
  grade: g,
  confidence,
}: {
  grade: Extract<Grade, { withheld: false }>;
  confidence?: number | null;
}) {
  const c = useCopy();
  const severity = {
    minor: c("Minor", "Leicht"),
    major: c("Major", "Schwer"),
    conceptual: c("Conceptual", "Verständnisfehler"),
  };
  return (
    <>
      <h3 tabIndex={-1} data-stage-focus>
        {g.score ?? "—"} / {g.max_score} ·{" "}
        {g.grader === "model"
          ? c("Model", "Modell")
          : g.grader === "owner"
            ? c("Self-assessed", "Selbst bewertet")
            : g.grader === "deterministic"
              ? c("Answer key", "Lösungsschlüssel")
              : c("No answer", "Keine Antwort")}
      </h3>
      {(g.uncertain || g.disputed) && (
        <strong>
          {g.disputed
            ? c("Disputed · no credit", "Angefochten · kein Nachweis")
            : c(
                "Couldn’t verify this answer. No credit recorded.",
                "Antwort nicht überprüfbar. Kein Nachweis erfasst.",
              )}
        </strong>
      )}
      {highConfidence(confidence) &&
        g.verified &&
        !g.disputed &&
        !g.uncertain &&
        g.grader &&
        (g.outcome === "failed" || g.outcome === "partial") && (
          <p>
            {c(
              "You rated your confidence " +
                confidence +
                "/4. What made your answer seem right? Find the first step where your reasoning differs from the solution.",
              "Du hast deine Sicherheit mit " +
                confidence +
                " von 4 bewertet. Warum erschien dir deine Antwort richtig? Finde den ersten Schritt, an dem dein Gedankengang von der Lösung abweicht.",
            )}
          </p>
        )}
      {(g.named_error || g.correction_hint) && (
        <div className="error-note">
          {g.named_error && (
            <p>
              <strong>{g.named_error}</strong>
              {g.error_severity && (
                <>
                  {" "}
                  · <small>{severity[g.error_severity]}</small>
                </>
              )}
            </p>
          )}
          {g.correction_hint && <Text text={g.correction_hint} />}
        </div>
      )}
    </>
  );
}
