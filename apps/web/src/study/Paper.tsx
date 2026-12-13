import type { Go } from "../shell/appRoute";
import { Confidence } from "./Confidence";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { apiUrl } from "../shared/api";
import { id, write } from "./api";
import type { Mock } from "./attemptTypes";
import { Problem, useCopy } from "./ui";
import { PaperQuestion } from "./PaperQuestion";
import { ExamTimer, useSeconds } from "./ExamTimer";

export type PaperView = Pick<
  Mock,
  "items" | "course_id" | "timed" | "finished_at" | "results" | "summary" | "now" | "ends_at"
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
  const [ratings, setRatings] = useState<Record<string, number>>({});
  const [locked, lock] = useState(false);
  const finish = useMutation({
    mutationFn: (confidence: Record<string, number>) => write(path + "/finish", { confidence }),
    onSuccess: () => refresh(),
  });
  const waiting = !worksheet && paper.timed && !paper.ends_at;
  const start = useMutation({
    mutationFn: () => write(path + "/start"),
    onSuccess: () => refresh(),
  });
  const [opened, setOpened] = useState(false);
  return (
    <section className="study item">
      <h2>
        {worksheet
          ? c("Today's worksheet", "Heutiges Aufgabenblatt")
          : c("Paper exam", "Klausur auf Papier")}
      </h2>
      {!finished && (
        <ol>
          <li>
            {c(
              "Print the questions or view them on screen.",
              "Drucke die Aufgaben oder öffne sie am Bildschirm.",
            )}
          </li>
          <li>
            {waiting
              ? c(
                  "Select “Start writing” after printing to start the timer. Write by hand.",
                  "Wähle nach dem Drucken „Schreiben starten“, um die Uhr zu starten. Schreibe von Hand.",
                )
              : c("Write your answers by hand.", "Schreibe deine Antworten von Hand.")}
          </li>
          <li>
            {c(
              "Select “I finished” before opening the solutions.",
              "Wähle vor dem Öffnen der Lösungen „Ich bin fertig“.",
            )}
          </li>
          <li>
            {c(
              "Rate your confidence for each answer.",
              "Bewerte deine Sicherheit für jede Antwort.",
            )}
          </li>
          <li>
            {c(
              "Check your answers against the grading criteria.",
              "Prüfe deine Antworten anhand der Bewertungskriterien.",
            )}
          </li>
          <li>
            {c(
              "Optionally add photos for a second opinion.",
              "Füge bei Bedarf Fotos für eine Zweitmeinung hinzu.",
            )}
          </li>
        </ol>
      )}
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
        <a target="_blank" rel="noopener" href={apiUrl(path + "/pdf")}>
          {c("Print exam", "Aufgaben drucken")}
        </a>
        <a target="_blank" rel="noopener" href={apiUrl(path + "/pdf?format=html")}>
          {c("View questions on screen", "Aufgaben am Bildschirm ansehen")}
        </a>
        {(!locked || finished) && (
          <a
            target="_blank"
            rel="noopener"
            href={apiUrl(path + "/solutions/pdf")}
            onClick={(e) => {
              if (finished) return;
              if (
                !window.confirm(
                  c(
                    "Opening solutions before you finish marks these attempts as assisted. Continue?",
                    "Wenn du die Lösungen vor Abschluss öffnest, zählen diese Versuche als unterstützt. Fortfahren?",
                  ),
                )
              )
                e.preventDefault();
              else setOpened(true);
            }}
          >
            {c("Print solutions", "Lösungen drucken")}
          </a>
        )}
      </div>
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
          <Problem error={start.error} />
          {waiting ? (
            <button
              className="primary-button"
              disabled={start.isPending}
              onClick={() => start.mutate()}
            >
              {c("Start writing", "Schreiben starten")}
            </button>
          ) : locked ? (
            <Confidence
              paper
              ids={paper.items.map((item) => item.id)}
              disabled={finish.isPending}
              ratings={ratings}
              setRatings={setRatings}
              submit={() => finish.mutate(ratings)}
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
              path={path + "/items/" + id(a.item.id)}
              agree={
                !paper.summary?.withheld
                  ? paper.summary?.agreement.find((row) => row.item_id === a.item.id)?.agree
                  : null
              }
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
