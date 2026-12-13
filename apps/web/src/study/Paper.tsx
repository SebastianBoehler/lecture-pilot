import type { Go } from "../shell/appRoute";
import { Confidence } from "./Confidence";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { apiUrl } from "../shared/api";
import { id, write } from "./api";
import type { Attempt, Mock } from "./attemptTypes";
import { Problem, useCopy } from "./ui";
import { Stem } from "./AnswerEditor";
import { GradeSummary } from "./Feedback";
import { Checklist, Reference } from "./Rubric";
import { ExamTimer, useSeconds } from "./ExamTimer";

export type PaperView = Pick<
  Mock,
  "items" | "attempts" | "finished_at" | "results" | "summary" | "now" | "ends_at"
>;
type Props = {
  paper: PaperView;
  path: string;
  refresh: () => Promise<unknown>;
  error: Error | null;
  worksheet?: boolean;
  go: Go;
};
export function Paper({ paper, path, refresh, error, worksheet, go }: Props) {
  const c = useCopy();
  const finished = !!paper.finished_at;
  const left = useSeconds(paper);
  const [locked, lock] = useState(false);
  const finish = useMutation({
    mutationFn: (confidence: Record<string, number>) => write(path + "/finish", { confidence }),
    onSuccess: () => refresh(),
  });
  const [blocked, setBlocked] = useState(false);
  const [opened, setOpened] = useState(false);
  function print(solutions: boolean) {
    if (
      solutions &&
      !finished &&
      !window.confirm(
        c(
          "Opening solutions before you finish marks these attempts as assisted. Continue?",
          "Wenn du die Lösungen vor Abschluss öffnest, zählen diese Versuche als unterstützt. Fortfahren?",
        ),
      )
    )
      return;
    const tab = window.open(apiUrl(path + (solutions ? "/solutions/pdf" : "/pdf")), "_blank");
    setBlocked(!tab);
    if (tab) {
      tab.opener = null;
      if (solutions && !finished) setOpened(true);
    }
  }
  return (
    <section className="study item">
      <h2>
        {worksheet
          ? c("Today's worksheet", "Heutiges Aufgabenblatt")
          : c("Paper exam", "Klausur auf Papier")}
      </h2>
      {!finished && <ExamTimer left={left} />}
      {!finished && left === 0 && (
        <p role="alert">
          {c(
            "Time is up. Put down your pen and finish.",
            "Die Zeit ist um. Lege den Stift weg und schließe ab.",
          )}
        </p>
      )}
      <p>
        {paper.items.length} {c("questions", "Aufgaben")}
      </p>
      <div className="row">
        <button onClick={() => print(false)}>{c("Print exam", "Aufgaben drucken")}</button>
        <button disabled={locked && !finished} onClick={() => print(true)}>
          {c("Print solutions", "Lösungen drucken")}
        </button>
      </div>
      {blocked && (
        <p role="alert">
          {c("Allow pop-ups to open the print view.", "Erlaube Pop-ups für die Druckansicht.")}
        </p>
      )}
      {opened && (
        <p role="status">
          {c(
            "Early solution access counts as assisted practice.",
            "Vorzeitiger Lösungszugriff zählt als unterstützte Übung.",
          )}
        </p>
      )}
      {!finished ? (
        <>
          <p>
            {c(
              "Finish all answers before opening solutions. Early access counts as assisted practice.",
              "Schließe alle Antworten vor dem Öffnen der Lösungen ab. Früher Zugriff zählt als unterstützte Übung.",
            )}
          </p>
          {locked ? (
            <Confidence
              paper
              ids={paper.items.map((item) => (worksheet ? paper.attempts[item.id] : item.id))}
              disabled={finish.isPending}
              submit={finish.mutate}
            />
          ) : (
            <button
              className="primary-button"
              disabled={finish.isPending}
              onClick={() => {
                if (
                  window.confirm(
                    c(
                      "Finish all answers and rate your confidence? You cannot undo this.",
                      "Alle Antworten abschließen und Sicherheit bewerten? Das ist endgültig.",
                    ),
                  )
                )
                  lock(true);
              }}
            >
              {c("I finished", "Ich bin fertig")}
            </button>
          )}
          <Problem error={finish.error} />
        </>
      ) : (
        <>
          <p>
            {c(
              "Tick only the ideas you wrote down. Self-grades guide scheduling. Verification requires agreement with a second opinion or a resolved grade.",
              "Markiere nur aufgeschriebene Gedanken. Die Selbstbewertung steuert die Planung. Ein Nachweis braucht ein übereinstimmendes Zweiturteil oder eine geklärte Bewertung.",
            )}
          </p>
          {!paper.results?.length && (
            <p role="alert">{c("Missing exam results.", "Prüfungsergebnisse fehlen.")}</p>
          )}
          {paper.results?.map((a, i) => (
            <PaperQuestion
              key={a.attempt_id}
              a={a}
              number={i + 1}
              path={path + "/items/" + id(worksheet ? a.attempt_id : a.item.id)}
              agree={paper.summary?.agreement.find((row) => row.item_id === a.item.id)?.agree}
              go={go}
              refresh={refresh}
            />
          ))}
        </>
      )}
      <Problem error={error} retry={refresh} />
    </section>
  );
}

function PaperQuestion({
  a,
  number,
  path,
  agree,
  go,
  refresh,
}: {
  a: Attempt;
  number: number;
  path: string;
  agree?: boolean | null;
  go: Go;
  refresh: Props["refresh"];
}) {
  const c = useCopy();
  const [checked, setMet] = useState<string[]>([]);
  const met = a.criteria_met ?? checked;
  const [file, setFile] = useState<File>();
  const saved = a.criteria_met != null;
  const action = useMutation({
    mutationFn: async (photo: boolean) => {
      if (!photo) return write(path + "/self-grade", { criteria_met: met });
      const body = new FormData();
      body.append("images[]", file!);
      return write(path + "/photo", body);
    },
    onSuccess: () => refresh(),
  });
  const r = a.reveal;
  const g = a.grade;
  if (!r)
    return <p role="alert">{c("Missing grading criteria.", "Bewertungskriterien fehlen.")}</p>;
  const points = r.criteria.reduce((sum, x) => sum + (met.includes(x.id) ? x.points : 0), 0);
  const total = r.criteria.reduce((sum, x) => sum + x.points, 0);
  return (
    <section className="line">
      <h3>
        {c("Question", "Aufgabe")} {number}
      </h3>
      <Stem item={a.item} />
      {a.assisted && <strong>{c("Assisted practice", "Unterstützte Übung")}</strong>}
      <Reference item={a.item} reveal={r} />
      <fieldset disabled={saved || action.isPending}>
        <Checklist reveal={r} met={met} setMet={setMet} />
        <strong>
          {c("Self-graded", "Selbst bewertet")} · {points} / {total} P
        </strong>
        {!saved && (
          <button onClick={() => action.mutate(false)}>
            {c("Save self-grade", "Selbstbewertung speichern")}
          </button>
        )}
      </fieldset>
      {saved && (
        <>
          {g?.status === "done" && !g.withheld ? (
            <>
              <GradeSummary grade={g} />
              {(g.disputed || agree === false) && (
                <button
                  onClick={() =>
                    go({ view: "attempt", courseId: a.course_id, attemptId: a.attempt_id })
                  }
                >
                  {c("Review disagreement", "Abweichung prüfen")}
                </button>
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
              <button
                onClick={() =>
                  go({ view: "attempt", courseId: a.course_id, attemptId: a.attempt_id })
                }
              >
                {c("Review and retry grading", "Bewertung prüfen und erneut versuchen")}
              </button>
            </>
          ) : g?.status === "pending" ? (
            <p role="status">{c("Grading…", "Bewertung läuft…")}</p>
          ) : (
            <fieldset disabled={action.isPending}>
              <label>
                {c("Second opinion · photo of answer", "Zweitmeinung · Foto der Antwort")} {number}{" "}
                <input
                  type="file"
                  accept="image/png,image/jpeg"
                  onChange={(e) => setFile(e.target.files?.[0])}
                />
              </label>
              <button disabled={!file} onClick={() => action.mutate(true)}>
                {c("Request second opinion", "Zweitmeinung einholen")}
              </button>
            </fieldset>
          )}
        </>
      )}
      <Problem error={action.error} />
    </section>
  );
}
