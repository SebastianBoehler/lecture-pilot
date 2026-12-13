import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { gradePending, browserGradesPending, useJob, usePlan, useRead, zone } from "./query";
import type { Graph } from "./types";
import { id, study, write, knowledge } from "./api";
import { Loading, Problem, useCopy } from "./ui";
import { useExams } from "./MockGate";
import { Results } from "./ExamResults";
import { deadlineReached } from "./ExamTimer";
import { BrowserExam } from "./BrowserExam";
import { Paper } from "./Paper";
import type { Mock } from "./attemptTypes";
import type { Go } from "../shell/appRoute";

type Props = { cid: string; mid?: string; go: Go };
export default function Exam({ cid, mid, go }: Props) {
  if (!mid) return <Setup cid={cid} go={go} />;
  return <Session cid={cid} go={go} path={study(cid) + "/mocks/" + id(mid)} />;
}

function Setup({ cid, go }: Props) {
  const c = useCopy();
  const { query, open } = useExams(cid);
  const plan = usePlan();
  const [delivery, setDelivery] = useState<Mock["delivery"]>("browser");
  const [timed, setTimed] = useState(true);
  const [minutes, setMinutes] = useState("");
  const sealed = plan.data?.courses
    .find((x) => x.course_id === cid)
    ?.entries.some((e) => e.kind === "sealed_mock");
  const [scope, setScope] = useState(false);
  const [concepts, setConcepts] = useState<string[]>([]);
  const [generated, includeGenerated] = useState<boolean>();
  const graph = useRead<Graph>(knowledge(cid) + "/concepts", scope);
  const enter = (mockId: string) => go({ view: "mock", courseId: cid, mockId });
  const start = useMutation({
    mutationFn: (kind: Mock["kind"]) =>
      write<Mock>(study(cid) + "/mocks", {
        kind,
        delivery,
        timed,
        timezone: zone(),
        outside_window_ok: kind === "sealed" && !sealed ? true : undefined,
        concept_ids: kind === "mock" && concepts.length ? concepts : undefined,
        include_generated: kind === "mock" ? generated : undefined,
        minutes: timed && minutes ? Number(minutes) : undefined,
      }),
    onSuccess: (m) => enter(m.mock_id),
  });
  if (!query.data || query.error) return <Loading query={query} />;
  const finished = query.data.mocks.filter((m) => m.finished_at || m.submitted_at);
  const label = (d: Mock["delivery"]) =>
    d === "browser" ? c("Browser", "Browser") : c("Paper", "Papier");
  return (
    <section className="study">
      <h2>{c("Mock exam", "Probeklausur")}</h2>
      {open?.map((m) => (
        <button key={m.mock_id} className="primary-button" onClick={() => enter(m.mock_id)}>
          {c("Resume exam", "Prüfung fortsetzen")} · {label(m.delivery)} ·{" "}
          {m.started_at
            ? new Date(m.started_at).toLocaleString()
            : c("Not started", "Noch nicht gestartet")}
        </button>
      ))}
      {!open?.length && (
        <>
          <fieldset disabled={start.isPending} className="row">
            <legend>{c("Where will you answer?", "Wo möchtest du antworten?")}</legend>
            {(["browser", "paper"] as const).map((d) => (
              <label key={d} className="option">
                <input
                  type="radio"
                  name="delivery"
                  checked={delivery === d}
                  onChange={() => setDelivery(d)}
                />
                {label(d)}
              </label>
            ))}
          </fieldset>
          <div className="row">
            <label className="option">
              <input type="checkbox" checked={timed} onChange={(e) => setTimed(e.target.checked)} />
              {c("Timed", "Mit Zeitlimit")}
            </label>
            {timed && (
              <>
                <label>
                  {c("Minutes (optional)", "Minuten (optional)")}{" "}
                  <input
                    type="number"
                    min={5}
                    max={600}
                    aria-describedby="mock-minutes-help"
                    value={minutes}
                    onChange={(e) => setMinutes(e.target.value)}
                  />
                </label>
                <small id="mock-minutes-help">
                  {c("5–600 minutes, whole numbers only.", "5–600 Minuten, nur ganze Zahlen.")}
                </small>
              </>
            )}
          </div>
          <details onToggle={(e) => setScope(e.currentTarget.open)}>
            <summary>{c("Mock scope", "Themen der Probeklausur")}</summary>
            <p>
              {c(
                "Leave all topics unchecked to cover the course. These settings do not change the sealed paper.",
                "Ohne Auswahl gilt der ganze Kurs. Die versiegelte Klausur bleibt unverändert.",
              )}
            </p>
            <label className="option">
              <input
                type="checkbox"
                checked={generated ?? false}
                onChange={(e) => includeGenerated(e.target.checked)}
              />
              {c("Include generated questions", "Generierte Aufgaben einbeziehen")}
            </label>
            {graph.data?.concepts
              .filter((x) => !x.owner_flags.not_examined)
              .map((x) => (
                <label className="option" key={x.id}>
                  <input
                    type="checkbox"
                    checked={concepts.includes(x.id)}
                    onChange={(e) =>
                      setConcepts(
                        e.target.checked ? [...concepts, x.id] : concepts.filter((k) => k !== x.id),
                      )
                    }
                  />
                  {x.title}
                </label>
              ))}
            {scope && !graph.data && <Loading query={graph} />}
          </details>
          {timed && (
            <p>
              {delivery === "paper"
                ? c(
                    "Print first. The timer starts when you select “Start writing”.",
                    "Drucke zuerst die Aufgaben. Die Uhr läuft erst ab „Schreiben starten“.",
                  )
                : c("The timer starts immediately.", "Die Zeit läuft ab dem Start.")}
            </p>
          )}
          <p>
            {delivery === "browser"
              ? c(
                  "Answers save automatically. Submit to see results.",
                  "Antworten werden automatisch gespeichert. Die Ergebnisse folgen nach Abgabe.",
                )
              : c(
                  "Print the questions, write by hand, then check each answer against the criteria.",
                  "Drucke die Aufgaben aus, löse sie von Hand und bewerte jede Antwort anhand der Kriterien.",
                )}
          </p>
          <fieldset
            className="row"
            disabled={
              start.isPending ||
              (timed &&
                !!minutes &&
                (!Number.isInteger(Number(minutes)) ||
                  Number(minutes) < 5 ||
                  Number(minutes) > 600))
            }
          >
            <button className="primary-button" onClick={() => start.mutate("mock")}>
              {c("Start mock", "Probeklausur starten")}
            </button>
            {plan.data && (
              <button
                onClick={() => {
                  if (
                    window.confirm(
                      !sealed
                        ? c(
                            "Open the reserved paper outside its planned window? You cannot undo this.",
                            "Reservierte Klausur außerhalb des geplanten Zeitraums unwiderruflich öffnen?",
                          )
                        : c(
                            "Open the reserved paper now? You cannot undo this.",
                            "Reservierte Klausur jetzt unwiderruflich öffnen?",
                          ),
                    )
                  )
                    start.mutate("sealed");
                }}
              >
                {c("Start sealed paper", "Versiegelte Klausur starten")}
              </button>
            )}
          </fieldset>
          <Problem error={start.error ?? plan.error} />
        </>
      )}
      {finished.length > 0 && <h3>{c("Past exams", "Bisherige Prüfungen")}</h3>}
      {finished.map((m) => (
        <button key={m.mock_id} onClick={() => enter(m.mock_id)}>
          {c("Review exam", "Prüfung ansehen")} · {label(m.delivery)} ·{" "}
          {m.started_at
            ? new Date(m.started_at).toLocaleString()
            : c("Not started", "Noch nicht gestartet")}
        </button>
      ))}
    </section>
  );
}

function Session({ path, cid, go }: Props & { path: string }) {
  const c = useCopy();
  const [unsaved, report] = useState<number[]>([]);
  const [waitingSince, setWaitingSince] = useState<string>();
  const query = useJob<Mock>(path, (m) => {
    if (m.delivery === "paper") return !!m.results?.some(gradePending);
    if (m.submitted_at) return browserGradesPending(m.results);
    // After a lost response, poll until submission or a fresh server clock grants more time.
    return !!waitingSince && (m.now === waitingSince || deadlineReached(m));
  });
  const m = query.data;
  if (!m) return <Loading query={query} />;
  if (m.delivery === "paper")
    return <Paper go={go} path={path} paper={m} refresh={query.refetch} error={query.error} />;
  return (
    <>
      {unsaved.length > 0 && (
        <p role="alert">
          {c("Unsaved edits in questions", "Ungespeicherte Änderungen bei Aufgaben")}{" "}
          {unsaved.join(", ")}.{" "}
          {c(
            "Only the last saved answers count.",
            "Nur die zuletzt gespeicherten Antworten zählen.",
          )}
        </p>
      )}
      <Problem error={query.error} retry={query.refetch} />
      {m.submitted_at ? (
        <section className="study">
          <Results summary={m.summary} cid={cid} results={m.results ?? []} go={go} />
        </section>
      ) : (
        <BrowserExam
          path={path}
          mock={m}
          report={report}
          waitForSubmission={() => setWaitingSince(m.now)}
        />
      )}
    </>
  );
}
