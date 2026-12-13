import { ApiRequestError } from "../shared/apiRequest";
import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Clock3, FileText } from "lucide-react";
import { useRead, zone } from "./query";
import { knowledge, study, write } from "./api";
import { Scope } from "./ExamScope";
import { Loading, Problem, useCopy } from "./ui";
import { useExams } from "./MockGate";
import type { Mock } from "./attemptTypes";
import type { Go } from "../shell/appRoute";

type Preview = {
  question_count: number;
  estimated_minutes: number;
  minutes: number;
  needs_confirmation: boolean;
  open_mock_id: string | null;
};

export function ExamSetup({ cid, go }: { cid: string; go: Go }) {
  const c = useCopy();
  const { query, open } = useExams(cid);
  const enter = (mockId: string) => go({ view: "mock", courseId: cid, mockId });
  if (!query.data || query.error) return <Loading query={query} />;
  const finished = query.data.mocks.filter((m) => m.finished_at || m.submitted_at);
  const delivery = (d: Mock["delivery"]) =>
    d === "browser" ? c("Browser", "Browser") : c("Paper", "Papier");
  return (
    <section className="study exam-setup">
      <h2 className="page-heading">{c("Practice exam", "Probeklausur")}</h2>
      {open?.length ? (
        open.map((m) => (
          <div className="study" key={m.mock_id}>
            <p>
              {m.kind === "sealed"
                ? c("Reserved past exam", "Reservierte Altklausur")
                : c("Course practice", "Kursaufgaben")}{" "}
              · {delivery(m.delivery)}
            </p>
            <button className="primary-button" onClick={() => enter(m.mock_id)}>
              {c("Resume exam", "Prüfung fortsetzen")}
            </button>
          </div>
        ))
      ) : (
        <Launcher
          go={go}
          cid={cid}
          reserved={query.data.reserved_paper === "available"}
          enter={enter}
        />
      )}
      {!!finished.length && (
        <details className="line">
          <summary>
            {c("Past exams", "Bisherige Prüfungen")} ({finished.length})
          </summary>
          {finished.map((m) => (
            <div key={m.mock_id}>
              <button onClick={() => enter(m.mock_id)}>
                {c("Review exam", "Prüfung ansehen")} · {delivery(m.delivery)} ·{" "}
                {new Date((m.finished_at ?? m.submitted_at)!).toLocaleString(
                  document.documentElement.lang,
                )}
              </button>
            </div>
          ))}
        </details>
      )}
    </section>
  );
}

function Launcher({
  go,
  cid,
  reserved,
  enter,
}: {
  cid: string;
  go: Go;
  reserved: boolean;
  enter: (id: string) => void;
}) {
  const c = useCopy();
  const path = study(cid) + "/mocks";
  const [useReserved, setReserved] = useState(false);
  const sealed = reserved && useReserved;
  const [delivery, setDelivery] = useState<Mock["delivery"]>("browser");
  const [timed, setTimed] = useState(true);
  const [minutes, setMinutes] = useState("60");
  const [concepts, setConcepts] = useState<string[]>([]);
  const [generated, includeGenerated] = useState(false);
  const duration = Number(minutes);
  const valid =
    sealed || !timed || (Number.isInteger(duration) && duration >= 5 && duration <= 600);
  const body = {
    kind: sealed ? "sealed" : "mock",
    delivery,
    timed,
    timezone: zone(),
    minutes: !sealed && timed ? duration : undefined,
    concept_ids: !sealed && concepts.length ? concepts : undefined,
    include_generated: !sealed && generated ? true : undefined,
  };
  const preview = useQuery({
    queryKey: [path, "preview", body],
    enabled: valid,
    queryFn: () => write<Preview>(path + "/preview", body),
  });
  const size = valid && !preview.isFetching && !preview.error ? preview.data : undefined;
  const start = useMutation({
    mutationFn: () =>
      write<Mock>(path, {
        ...body,
        outside_window_ok: sealed && size?.needs_confirmation ? true : undefined,
      }),
    onSuccess: (m) => enter(m.mock_id),
  });
  function begin() {
    if (!size || start.isPending) return;
    if (size.open_mock_id) return enter(size.open_mock_id);
    if (
      sealed &&
      !window.confirm(
        size.needs_confirmation
          ? c(
              "Open the reserved paper outside its planned window? You can only use it once.",
              "Reservierte Klausur außerhalb des vorgesehenen Zeitraums öffnen? Du kannst sie nur einmal nutzen.",
            )
          : c(
              "Open the reserved paper now? You can only use it once.",
              "Reservierte Klausur jetzt öffnen? Du kannst sie nur einmal nutzen.",
            ),
      )
    )
      return;
    start.mutate();
  }
  const graph = useRead(
    knowledge(cid) + "/concepts",
    preview.error instanceof ApiRequestError && preview.error.status === 409,
  );
  if (graph.error instanceof ApiRequestError && graph.error.status === 409)
    return (
      <div className="study">
        <p>
          {c(
            "Prepare your materials before starting a practice exam.",
            "Bereite deine Materialien vor der ersten Probeklausur vor.",
          )}
        </p>
        <button className="primary-button" onClick={() => go({ view: "materials", courseId: cid })}>
          {c("Open materials", "Materialien öffnen")}
        </button>
      </div>
    );
  const paper = delivery === "paper";
  return (
    <div className="study-spread">
      <fieldset className="exam-options" disabled={start.isPending}>
        {reserved && (
          <fieldset>
            <legend>{c("Questions", "Aufgaben")}</legend>
            <div className="row">
              {[false, true].map((value) => (
                <label key={String(value)} className="option">
                  <input
                    type="radio"
                    name="source"
                    checked={sealed === value}
                    onChange={() => setReserved(value)}
                  />
                  {value
                    ? c("Reserved past exam", "Reservierte Altklausur")
                    : c("Course practice", "Kursaufgaben")}
                </label>
              ))}
            </div>
            {sealed && (
              <p>
                {c(
                  "Kept out of practice. You can sit it once.",
                  "Vom Üben ausgeschlossen. Du kannst sie einmal schreiben.",
                )}
              </p>
            )}
          </fieldset>
        )}
        <fieldset>
          <legend>{c("Where will you answer?", "Wo möchtest du antworten?")}</legend>
          <div className="row">
            {(["browser", "paper"] as const).map((d) => (
              <label key={d} className="option">
                <input
                  type="radio"
                  name="delivery"
                  checked={delivery === d}
                  onChange={() => setDelivery(d)}
                />
                {d === "paper" ? c("Paper", "Papier") : "Browser"}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="row">
          <label className="option">
            <input type="checkbox" checked={timed} onChange={(e) => setTimed(e.target.checked)} />
            {c("Timed", "Mit Zeitlimit")}
          </label>
          {timed && !sealed && (
            <label>
              {c("Minutes", "Minuten")}{" "}
              <input
                type="number"
                min={5}
                max={600}
                required
                value={minutes}
                onChange={(e) => setMinutes(e.target.value)}
                aria-invalid={!valid}
                aria-describedby="range"
              />
            </label>
          )}
        </div>
        {timed && !sealed && (
          <small id="range">
            {c("5–600 minutes, whole numbers only.", "5–600 Minuten, nur ganze Zahlen.")}
          </small>
        )}
        {!sealed && (
          <Scope
            cid={cid}
            generated={generated}
            includeGenerated={includeGenerated}
            concepts={concepts}
            setConcepts={setConcepts}
          />
        )}
      </fieldset>
      <aside className="study study-margin sheet" aria-live="polite">
        {preview.isFetching && (
          <p>{c("Checking available questions…", "Verfügbare Aufgaben werden geprüft…")}</p>
        )}
        {size && (
          <>
            <strong>
              <FileText size={17} /> {size.question_count}{" "}
              {size.question_count === 1 ? c("question", "Aufgabe") : c("questions", "Aufgaben")}
            </strong>
            <span>
              <Clock3 size={17} /> {c("About", "Etwa")} {size.estimated_minutes} min
            </span>
            {timed && (
              <p>
                {size.minutes} {c("min time limit", "Minuten Zeitlimit")}
              </p>
            )}
          </>
        )}
        {valid && <Problem error={preview.error} retry={preview.refetch} />}
        <button className="primary-button" disabled={!size || start.isPending} onClick={begin}>
          {size?.open_mock_id
            ? c("Resume exam", "Prüfung fortsetzen")
            : paper
              ? c("Prepare printable exam", "Druckversion vorbereiten")
              : c("Start practice exam", "Probeklausur starten")}
        </button>
        {size && (
          <>
            {" "}
            <p>
              {paper
                ? c(
                    "Print the questions first. Solutions unlock when you finish.",
                    "Drucke zuerst die Aufgaben. Nach Abschluss werden die Lösungen freigegeben.",
                  )
                : c("Answers save automatically.", "Antworten werden automatisch gespeichert.")}
            </p>
            {timed && (
              <p>
                {paper
                  ? c(
                      "The timer starts when you select “Start writing”.",
                      "Die Zeit läuft ab „Schreiben starten“.",
                    )
                  : c("The timer starts when you begin.", "Die Zeit läuft ab dem Start.")}
              </p>
            )}
          </>
        )}
        <Problem error={start.error} />
      </aside>
    </div>
  );
}
