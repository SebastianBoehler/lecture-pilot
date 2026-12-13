import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiUrl } from "../shared/api";
import { write } from "./api";
import { useJob } from "./query";
import { Text, options } from "./AnswerEditor";
import { useCopy, Problem } from "./ui";
import type { Item } from "./types";
import type { Answer, Attempt, Grade, Correction } from "./attemptTypes";

export function Submitted({ item, answer }: { item: Item; answer: Answer }) {
  const c = useCopy();
  return (
    <section className="line">
      <h3>{c("Your answer", "Deine Antwort")}</h3>
      {answer.could_not_start && <p>{c("I can't start", "Ich finde keinen Ansatz")}</p>}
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
}: {
  path: string;
  attempt: Attempt;
  pending: boolean;
  mark: (ids: string[]) => Promise<Attempt>;
}) {
  const c = useCopy();
  const client = useQueryClient();
  const [met, setMet] = useState<string[]>(a.criteria_met ?? []);
  const [saved, setSaved] = useState(!!a.criteria_met);
  const gradePath = path + "/grade";
  const query = useJob<Grade>(
    gradePath,
    (g) => g.status === "pending",
    !a.grade || a.grade.status === "pending",
  );
  const resolution = useMutation({
    mutationFn: (decision: "dispute" | "upheld" | "overturned" | "voided") =>
      decision === "dispute"
        ? write<Grade>(path + "/dispute")
        : write<Grade>(path + "/resolve", {
            resolution: decision,
            criteria_met: decision === "overturned" ? met : undefined,
          }),
    onSuccess: (g) => {
      client.setQueryData([gradePath], g);
      client.setQueryData([path], { ...a, grade: g });
    },
  });
  const grade = a.grade && a.grade.status !== "pending" ? a.grade : query.data;
  const r = a.reveal;
  return (
    <>
      {r && (
        <section className="line">
          <h3>{c("Reference", "Musterlösung")}</h3>
          {r.reference_markdown && <Text text={r.reference_markdown} />}
          {r.numeric_answer != null && <p>{r.numeric_answer}</p>}
          {a.item.choices.map((o) => (
            <div key={o.id}>
              {o.id === r.correct_choice && <strong>{c("Correct", "Richtig")} · </strong>}
              <Text text={o.text} />
              {r.option_explanations?.[o.id] && <Text text={r.option_explanations[o.id]} />}
            </div>
          ))}
          <fieldset disabled={pending || resolution.isPending || (saved && !grade?.disputed)}>
            <legend>
              {c("Which criteria did you meet?", "Welche Kriterien hast du erfüllt?")} ·{" "}
              {r.criteria_source === "generated"
                ? c("Generated", "Generiert")
                : c("From reference", "Aus Musterlösung")}
            </legend>
            {r.criteria.map((x) => (
              <label key={x.id} className="option">
                <input
                  type="checkbox"
                  checked={met.includes(x.id)}
                  onChange={(e) =>
                    setMet(e.target.checked ? [...met, x.id] : met.filter((k) => k !== x.id))
                  }
                />
                <Text text={x.text} />
                <small>{x.points} P</small>
              </label>
            ))}
            {!saved && (
              <button
                onClick={() =>
                  void mark(met).then(
                    () => setSaved(true),
                    () => {},
                  )
                }
              >
                {c("Save self-mark", "Selbsteinschätzung speichern")}
              </button>
            )}
          </fieldset>
        </section>
      )}
      <Problem error={query.error} retry={query.refetch} />
      {(!grade || grade.status === "pending") && !query.error && (
        <p role="status">{c("Grading…", "Bewertung läuft…")}</p>
      )}
      {grade?.status === "failed" && (
        <p role="alert">{grade.error ?? c("Grading failed.", "Bewertung fehlgeschlagen.")}</p>
      )}
      {grade?.status === "done" && (
        <section className="line">
          <GradeSummary grade={grade} />
          {grade.verdicts.map((v) => (
            <div key={v.criterion_id}>
              <strong>{v.met ? c("Met", "Erfüllt") : c("Missing", "Fehlt")}</strong>
              <Text
                text={r?.criteria.find((x) => x.id === v.criterion_id)?.text ?? v.criterion_id}
              />
              {v.quote && <blockquote>{v.quote}</blockquote>}
            </div>
          ))}
          <fieldset disabled={resolution.isPending || pending} className="row">
            {grade.disputed ? (
              <>
                <button onClick={() => resolution.mutate("upheld")}>
                  {c("Uphold grade", "Bewertung bestätigen")}
                </button>
                <button onClick={() => resolution.mutate("overturned")}>
                  {c("Use checked criteria", "Markierte Kriterien übernehmen")}
                </button>
                <button onClick={() => resolution.mutate("voided")}>
                  {c("Void grade", "Bewertung verwerfen")}
                </button>
              </>
            ) : (
              <button onClick={() => resolution.mutate("dispute")}>
                {c("Dispute grade", "Bewertung anfechten")}
              </button>
            )}
          </fieldset>
          <Problem error={resolution.error} />
          {a.correction ? (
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
            </>
          ) : (
            !grade.disputed &&
            (grade.named_error || grade.score < grade.max_score) && <Revise path={path} />
          )}
        </section>
      )}
    </>
  );
}
export function GradeSummary({ grade: g }: { grade: Grade }) {
  const c = useCopy();
  const severity = {
    minor: c("Minor", "Leicht"),
    major: c("Major", "Schwer"),
    conceptual: c("Conceptual", "Verständnisfehler"),
  };
  return (
    <>
      <h3>
        {g.score} / {g.max_score} ·{" "}
        {g.grader === "model"
          ? c("Model", "Modell")
          : g.grader === "owner"
            ? c("Self-assessed", "Selbst bewertet")
            : c("Answer key", "Lösungsschlüssel")}
      </h3>
      {(g.uncertain || g.disputed) && (
        <strong>
          {g.disputed
            ? c("Disputed · no credit", "Angefochten · kein Nachweis")
            : c("Uncertain · no credit", "Unsicher · kein Nachweis")}
        </strong>
      )}
      {g.named_error && (
        <p>
          <strong>{g.named_error}</strong> {g.error_severity && severity[g.error_severity]}
        </p>
      )}
      {g.correction_hint && <Text text={g.correction_hint} />}
    </>
  );
}
function Revise({ path }: { path: string }) {
  const c = useCopy();
  const [markdown, setMarkdown] = useState("");
  const client = useQueryClient();
  const correction = useMutation({
    mutationFn: () => write<Correction>(path + "/correction", { markdown }),
    onSuccess: (correction) =>
      client.setQueryData<Attempt>(
        [path],
        (a) => a && { ...a, correction: { markdown, ...correction } },
      ),
  });
  return (
    <fieldset disabled={correction.isPending}>
      <label>
        {c("Correct the first faulty step", "Korrigiere den ersten fehlerhaften Schritt")}
        <textarea value={markdown} onChange={(e) => setMarkdown(e.target.value)} />
      </label>
      <button disabled={!markdown.trim()} onClick={() => correction.mutate()}>
        {c("Check correction", "Korrektur prüfen")}
      </button>
      <Problem error={correction.error} />
    </fieldset>
  );
}
