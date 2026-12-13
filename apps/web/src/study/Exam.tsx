import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { useJob, usePlan } from "./query";
import { id, study, write } from "./api";
import { Loading, Problem, useCopy } from "./ui";
import { useExams } from "./MockGate";
import { Results } from "./ExamResults";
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
  const enter = (mockId: string) => go({ view: "mock", courseId: cid, mockId });
  const start = useMutation({
    mutationFn: (kind: Mock["kind"]) =>
      write<Mock>(study(cid) + "/mocks", {
        kind,
        delivery,
        timed,
        minutes: timed && minutes ? Number(minutes) : undefined,
      }),
    onSuccess: (m) => enter(m.mock_id),
  });
  if (!query.data || query.error) return <Loading query={query} />;
  const sealed = plan.data?.courses
    .find((x) => x.course_id === cid)
    ?.entries.some((e) => e.kind === "sealed_mock");
  const finished = query.data.mocks.filter((m) => m.finished_at || m.submitted_at);
  const label = (d: Mock["delivery"]) =>
    d === "browser" ? c("Browser", "Browser") : c("Paper", "Papier");
  return (
    <section className="study">
      <h2>{c("Mock exam", "Probeklausur")}</h2>
      {open?.map((m) => (
        <button key={m.mock_id} className="primary-button" onClick={() => enter(m.mock_id)}>
          {c("Resume exam", "Prüfung fortsetzen")} · {label(m.delivery)} ·{" "}
          {new Date(m.started_at).toLocaleString()}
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
              <label>
                {c("Minutes (optional)", "Minuten (optional)")}{" "}
                <input
                  type="number"
                  min={1}
                  value={minutes}
                  onChange={(e) => setMinutes(e.target.value)}
                />
              </label>
            )}
          </div>
          {timed && <p>{c("The timer starts immediately.", "Die Zeit läuft ab dem Start.")}</p>}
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
              (timed && !!minutes && (!Number.isInteger(Number(minutes)) || Number(minutes) < 1))
            }
          >
            <button className="primary-button" onClick={() => start.mutate("mock")}>
              {c("Start mock", "Probeklausur starten")}
            </button>
            {sealed && (
              <button
                onClick={() => {
                  if (
                    window.confirm(
                      c(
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
          {new Date(m.started_at).toLocaleString()}
        </button>
      ))}
    </section>
  );
}

function Session({ path, cid, go }: Props & { path: string }) {
  const query = useJob<Mock>(path, (m) =>
    m.delivery === "browser"
      ? !!m.submitted_at &&
        (!m.results?.length || m.results.some((x) => !x.grade || x.grade.status === "pending"))
      : !!m.results?.some((x) => x.grade?.status === "pending"),
  );
  const m = query.data;
  if (!m) return <Loading query={query} />;
  if (m.delivery === "paper")
    return <Paper go={go} path={path} paper={m} refresh={query.refetch} error={query.error} />;
  if (m.submitted_at || m.results?.length)
    return (
      <section className="study">
        <Problem error={query.error} retry={query.refetch} />
        <Results summary={m.summary} cid={cid} results={m.results ?? []} go={go} />
      </section>
    );
  return <BrowserExam path={path} mock={m} />;
}
