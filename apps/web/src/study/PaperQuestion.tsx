import { Verdicts } from "./Verdicts";
import { lazy, Suspense, useState, useEffect, type RefObject } from "react";
import { useMutation } from "@tanstack/react-query";
import type { Go } from "../shell/appRoute";
import { hasApiCode } from "../shared/apiRequest";
import { write } from "./api";
import type { Attempt } from "./attemptTypes";
import { Problem, useCopy, Withheld } from "./ui";
import { Stem } from "./AnswerEditor";
import { GradeSummary } from "./Feedback";
import { Checklist, Reference } from "./Rubric";

const Images = lazy(() => import("./Images"));
export function PaperQuestion({
  a,
  editingRef,
  number,
  heading,
  path,
  agree,
  go,
  refresh,
}: {
  a: Attempt;
  editingRef: RefObject<boolean>;
  number: number;
  heading: RefObject<HTMLHeadingElement | null>;
  path: string;
  agree?: boolean | null;
  go: Go;
  refresh: () => Promise<unknown>;
}) {
  const c = useCopy();
  const [checked, setMet] = useState<string[]>([]);
  const met = a.criteria_met ?? checked;
  const [files, setFiles] = useState<File[]>([]);
  const [ink, setInk] = useState(false);
  const review = () => go({ view: "attempt", courseId: a.course_id, attemptId: a.attempt_id });
  const saved = a.self_mark === "saved" && a.criteria_met != null;
  const action = useMutation({
    mutationFn: async (photo: boolean) => {
      if (!photo) return write(path + "/self-grade", { criteria_met: met });
      const body = new FormData();
      for (const file of files) body.append("images[]", file);
      return write(path + "/photo", body);
    },
    onSuccess: () => refresh(),
    onError: (error) => {
      if (hasApiCode(error, 409, "self_grade_required")) return refresh();
    },
  });
  useEffect(() => {
    editingRef.current =
      (!saved && checked.length > 0) ||
      ink ||
      (files.length > 0 && (!a.grade || a.grade.status === "none"));
  }, [editingRef, saved, checked, ink, files, a.grade]);
  const r = a.reveal;
  const g = a.grade;
  if (!r)
    return <p role="alert">{c("Missing grading criteria.", "Bewertungskriterien fehlen.")}</p>;
  const points = r.criteria.reduce((sum, x) => sum + (met.includes(x.id) ? x.points : 0), 0);
  const total = r.criteria.reduce((sum, x) => sum + x.points, 0);
  return (
    <section className="line">
      <h3 tabIndex={-1} ref={heading}>
        {c("Question", "Aufgabe")} {number}
      </h3>
      <Stem item={a.item} />
      {a.assisted && <strong>{c("Assisted practice", "Unterstützte Übung")}</strong>}
      <Reference item={a.item} reveal={r} />
      {g?.withheld && <Withheld />}
      <fieldset disabled={saved || action.isPending}>
        <Checklist reveal={r} met={met} setMet={setMet} />
        {!g?.withheld && (
          <strong>
            {c("Self-graded", "Selbst bewertet")} · {points} / {total} P
          </strong>
        )}
        {!saved && (
          <button className="primary-button" onClick={() => action.mutate(false)}>
            {c("Save self-grade", "Selbstbewertung speichern")}
          </button>
        )}
      </fieldset>
      {saved && !g?.withheld && (
        <>
          {a.correction_allowed && (
            <button onClick={review}>{c("Correct this answer", "Antwort korrigieren")}</button>
          )}
          {g?.status === "done" ? (
            <>
              <GradeSummary grade={g} />
              <Verdicts grade={g} reveal={r} />
              {(g.disputed || agree === false) && (
                <button onClick={review}>{c("Review disagreement", "Abweichung prüfen")}</button>
              )}
              {agree === false && !g.disputed && g.dispute_allowed && (
                <p>
                  {c(
                    "Choose “Dispute grade” in the review to use your checked criteria.",
                    "Wähle in der Prüfung „Bewertung anfechten“, um deine markierten Kriterien zu übernehmen.",
                  )}
                </p>
              )}
              <strong>
                {agree == null
                  ? c("Agreement not verified", "Übereinstimmung ungeklärt")
                  : agree
                    ? c("Grades agree", "Bewertungen stimmen überein")
                    : c(
                        "Grades disagree · review needed",
                        "Abweichende Bewertungen · Prüfung nötig",
                      )}
              </strong>
            </>
          ) : g?.status === "failed" ? (
            <>
              <p role="alert">{g.error ?? c("Grading failed.", "Bewertung fehlgeschlagen.")}</p>
              <button onClick={review}>
                {c("Review and retry grading", "Bewertung prüfen und erneut versuchen")}
              </button>
            </>
          ) : g?.status === "pending" ? (
            <p role="status">{c("Photo sent · grading…", "Foto gesendet · Bewertung läuft…")}</p>
          ) : null}
        </>
      )}
      {((!saved && files.length > 0) || (saved && !g?.withheld && (!g || g.status === "none"))) && (
        <fieldset disabled={!saved || action.isPending}>
          <Suspense>
            <Images
              files={files}
              onChange={setFiles}
              onInk={setInk}
              label={
                c("Second opinion · photos of answer", "Zweitmeinung · Fotos der Antwort") +
                " " +
                number
              }
            />
          </Suspense>
          <button disabled={!files.length || ink} onClick={() => action.mutate(true)}>
            {c("Request second opinion", "Zweitmeinung einholen")}
          </button>
        </fieldset>
      )}
      {hasApiCode(action.error, 409, "self_grade_required") ? (
        <p role="alert">
          {c("Save your self-grade first.", "Speichere zuerst deine Selbstbewertung.")}
        </p>
      ) : (
        <Problem error={action.error} />
      )}
    </section>
  );
}
