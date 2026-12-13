import { PlanSets, setMode } from "./PlanSets";
import { DailyBudget } from "./DailyBudget";
import { lazy, Suspense, useState } from "react";
import { IssueProblem } from "./IssueProblem";
import { useMutation } from "@tanstack/react-query";
import { study, write } from "./api";
import { useIssue, usePlan } from "./query";
import type { Allocation, Entry } from "./types";
import type { Go } from "../shell/appRoute";
import { useCopy, percent, Problem, Loading } from "./ui";

const WorkedExample = lazy(() => import("./WorkedExample"));
export function Today({ cid, go }: { cid?: string; go: Go }) {
  const c = useCopy();
  const plan = usePlan();
  if (!plan.data) return <Loading query={plan} />;
  const courses = plan.data.courses.filter((x) => !cid || x.course_id === cid);
  const first =
    courses.find((x) => x.entries[0]?.kind === "resume") ?? courses.find((x) => x.entries.length);
  return (
    <section className="study">
      <h2>
        {c("Today", "Heute")} · {cid ? (courses[0]?.minutes ?? 0) : plan.data.daily_minutes} min
      </h2>
      {!cid && <DailyBudget minutes={plan.data.daily_minutes} refresh={plan.refetch} />}
      <PlanSets date={plan.data.date} courses={courses} cid={cid} go={go} />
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
        <Day
          key={x.course_id}
          day={x}
          go={go}
          refresh={plan.refetch}
          primary={first === x}
          global={!cid}
        />
      ))}
    </section>
  );
}

function Day({
  day,
  go,
  primary,
  global,
  refresh,
}: {
  day: Allocation;
  go: Go;
  primary: boolean;
  global: boolean;
  refresh: () => unknown;
}) {
  const c = useCopy();
  const cid = day.course_id;
  const [example, showExample] = useState("");
  const issue = useIssue(cid, go);
  const change = useMutation({
    mutationFn: (body: { kind: "skip_placement" | "set_course_minutes"; value?: number }) =>
      write(study(cid) + "/overrides", body),
    onSuccess: () => {
      void refresh();
    },
  });
  function start(e: Entry) {
    switch (e.kind) {
      case "resume":
        return go({ view: "attempt", courseId: cid, attemptId: e.attempt_ids[0] });
      case "lesson":
        return go({ view: "lesson", courseId: cid, conceptId: e.concept_ids[0] });
      case "sealed_mock":
      case "mock":
        return go({ view: "course", courseId: cid, tab: "exam" });
      default:
        if (e.mode && !setMode(e.mode) && e.item_id)
          issue.mutate({ item_id: e.item_id, mode: e.mode, entry_id: e.entry_id });
    }
  }
  const stages = {
    rate_confidence: c("Continue: rate your confidence", "Weiter: Sicherheit einschätzen"),
    reveal: c("Continue: see the solution", "Weiter: Lösung ansehen"),
    self_mark: c("Continue: mark your answer", "Weiter: Antwort bewerten"),
    correct: c("Continue: correct your answer", "Weiter: Antwort korrigieren"),
  };
  const entries = [...day.entries, ...day.pending].filter(
    (e) =>
      e.kind === "mock" ||
      e.kind === "sealed_mock" ||
      (!setMode(e.mode) && !e.mock_id && !e.worksheet_id),
  );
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
      {!day.entries.length && !day.pending.length && (
        <p>
          {c("No tasks planned.", "Keine Aufgaben geplant.")}{" "}
          <button onClick={() => go({ view: "materials", courseId: cid })}>
            {c("Materials", "Materialien")}
          </button>
        </p>
      )}
      {entries.map((e, i) => {
        if (e.kind === "error_review" && !e.mode)
          return (
            <div key={e.entry_id} className="row">
              {e.attempt_ids.map((attemptId, index) => (
                <button
                  key={attemptId}
                  onClick={() => go({ view: "attempt", courseId: cid, attemptId })}
                >
                  {e.label} · {index + 1}
                </button>
              ))}
              <span>{e.public_reason}</span>
            </div>
          );
        const available =
          e.kind === "resume"
            ? e.attempt_ids.length
            : e.kind === "lesson"
              ? e.concept_ids.length
              : e.kind === "mock" || e.kind === "sealed_mock" || (e.mode && e.item_id);
        return (
          <div key={e.entry_id} className="row">
            <button
              className={primary && i === 0 ? "primary-button" : "secondary-button"}
              disabled={issue.isPending || !available}
              onClick={() => (e.worked_example_item_id ? showExample(e.entry_id) : start(e))}
            >
              {e.kind === "resume" && e.stage ? stages[e.stage] : e.label} · {e.est_minutes} min
            </button>
            <span>{e.public_reason}</span>
            {e.worked_example_item_id && example === e.entry_id && (
              <Suspense>
                <WorkedExample
                  cid={cid}
                  itemId={e.worked_example_item_id}
                  start={() => start(e)}
                  disabled={issue.isPending}
                />
              </Suspense>
            )}
            {e.kind === "placement" && e === day.entries.find((x) => x.kind === "placement") && (
              <button
                disabled={change.isPending}
                onClick={() => {
                  if (window.confirm(c("Skip the placement checks?", "Einstufung überspringen?")))
                    change.mutate({ kind: "skip_placement" });
                }}
              >
                {c("Skip placement", "Einstufung überspringen")}
              </button>
            )}
          </div>
        );
      })}
      <IssueProblem error={issue.error} cid={cid} go={go} />
      <Problem error={change.error} />
      {day.displaced.length > 0 && (
        <>
          <h3>{c("Outside today’s budget", "Heute ohne Zeitbudget")}</h3>
          {day.displaced.map(({ entry: e, reason }, i) => (
            <p key={i}>
              <strong>{e.label}</strong>{" "}
              <span>{e.hide_method_title ? e.public_reason : reason}</span>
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
