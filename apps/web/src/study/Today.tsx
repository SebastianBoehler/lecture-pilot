import { useMutation, useQueryClient } from "@tanstack/react-query";
import { study, write } from "./api";
import { useIssue, useRead } from "./query";
import type { Allocation, Entry, Plan } from "./types";
import type { Go } from "../shell/appRoute";
import { useCopy, percent, Problem, Loading } from "./ui";

const path = "/study/today";
export function Today({ cid, go }: { cid?: string; go: Go }) {
  const c = useCopy();
  const plan = useRead<Plan>(path);
  if (!plan.data) return <Loading query={plan} />;
  const courses = plan.data.courses.filter((x) => !cid || x.course_id === cid);
  const first =
    courses.find((x) => x.entries[0]?.kind === "resume") ?? courses.find((x) => x.entries.length);
  return (
    <section className="study">
      <h2>
        {c("Today", "Heute")} · {cid ? (courses[0]?.minutes ?? 0) : plan.data.total_minutes} min
      </h2>
      {!cid && (
        <div className="row">
          {courses.map((x) => (
            <button
              key={x.course_id}
              onClick={() => go({ view: "course", courseId: x.course_id, tab: "today" })}
            >
              {x.title} · {x.minutes} min
            </button>
          ))}
        </div>
      )}
      {!courses.length && cid && (
        <button onClick={() => go({ view: "materials", courseId: cid })}>
          {c("Add or process materials", "Materialien hinzufügen oder verarbeiten")}
        </button>
      )}
      {courses.map((x) => (
        <Day key={x.course_id} day={x} go={go} primary={first === x} global={!cid} />
      ))}
    </section>
  );
}

function Day({
  day,
  go,
  primary,
  global,
}: {
  day: Allocation;
  go: Go;
  primary: boolean;
  global: boolean;
}) {
  const c = useCopy();
  const cid = day.course_id;
  const client = useQueryClient();
  const issue = useIssue(cid, go);
  const change = useMutation({
    mutationFn: (body: { kind: "skip_placement" | "set_course_minutes"; value?: number }) =>
      write(study(cid) + "/overrides", body),
    onSuccess: () => client.invalidateQueries({ queryKey: [path] }),
  });
  const names = {
    resume: c("Resume", "Fortsetzen"),
    placement: c("Start placement", "Einstufung starten"),
    lesson: c("Open lesson", "Lektion öffnen"),
    mock: c("Timed mock", "Probeklausur"),
    sealed_mock: c("Sealed paper", "Versiegelte Klausur"),
    review: c("Review", "Wiederholen"),
    mixed: c("Mixed practice", "Gemischt üben"),
    probe: c("Check prerequisites", "Vorwissen prüfen"),
    new: c("Start practice", "Übung starten"),
  };
  function start(e: Entry) {
    switch (e.kind) {
      case "resume":
        return e.attempt_id && go({ view: "attempt", courseId: cid, attemptId: e.attempt_id });
      case "lesson":
        return e.concept_id && go({ view: "lesson", courseId: cid, conceptId: e.concept_id });
      case "sealed_mock":
      case "mock":
        return go({ view: "course", courseId: cid, tab: "exam" });
      default:
        if (e.item_id) issue.mutate({ item_id: e.item_id, mode: e.kind, entry_id: e.entry_id });
    }
  }
  return (
    <section className="line">
      {global && (
        <h3>
          {day.title} · {day.minutes} min
        </h3>
      )}
      {day.messages.map((m, i) => (
        <p key={i}>{m}</p>
      ))}
      {!day.entries.length && (
        <p>
          {c("No tasks planned.", "Keine Aufgaben geplant.")}{" "}
          <button onClick={() => go({ view: "materials", courseId: cid })}>
            {c("Materials", "Materialien")}
          </button>
        </p>
      )}
      {day.entries.map((e, i) => {
        const available =
          e.kind === "resume"
            ? e.attempt_id
            : e.kind === "lesson"
              ? e.concept_id
              : e.kind === "mock" || e.kind === "sealed_mock" || e.item_id;
        return (
          <div key={e.entry_id} className="row">
            <button
              className={primary && i === 0 ? "primary-button" : "secondary-button"}
              disabled={issue.isPending || !available}
              onClick={() => start(e)}
            >
              {names[e.kind]} · {e.est_minutes} min
            </button>
            <span>{e.reason}</span>
            {e.kind === "placement" &&
              i === day.entries.findIndex((x) => x.kind === "placement") && (
                <button
                  disabled={change.isPending}
                  onClick={() => change.mutate({ kind: "skip_placement" })}
                >
                  {c("Skip placement", "Einstufung überspringen")}
                </button>
              )}
          </div>
        );
      })}
      <Problem error={issue.error ?? change.error} />
      {day.displaced.length > 0 && (
        <>
          <h3>{c("Outside today’s budget", "Heute ohne Zeitbudget")}</h3>
          {day.displaced.map((e, i) => (
            <p key={i}>
              <strong>
                {names[e.kind]} · {e.concept_id ?? e.item_id}
              </strong>{" "}
              <span>{e.reason}</span>
            </p>
          ))}
        </>
      )}
      {day.uncovered.length > 0 && (
        <>
          <h3>{c("Topics without coverage", "Nicht abgedeckte Themen")}</h3>
          {day.uncovered.map((x) => (
            <p key={x.concept_id}>
              {x.title} · {percent(x.exam_weight)}
            </p>
          ))}
        </>
      )}
      <details>
        <summary>{c("Adjust minutes", "Minuten anpassen")}</summary>
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            change.mutate({
              kind: "set_course_minutes",
              value: Number(new FormData(e.currentTarget).get("minutes")),
            });
          }}
        >
          <label>
            {c("Minutes", "Minuten")}{" "}
            <input
              type="number"
              min="0"
              max="1440"
              name="minutes"
              required
              defaultValue={day.minutes}
            />
          </label>
          <button disabled={change.isPending}>{c("Apply", "Übernehmen")}</button>
        </form>
      </details>
    </section>
  );
}
