import { lazy, Suspense, useEffect, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { usePlanText } from "../i18n/planNotes";
import type { Go } from "../shell/appRoute";
import { study, write } from "./api";
import { IssueProblem } from "./IssueProblem";
import { takeContinue } from "./continueFlag";
import { PlanSets, setMode } from "./PlanSets";
import { PlanHero, StartBar } from "./PlanHero";
import { PlanDetails, useEntryText } from "./PlanDetails";
import { usePlan, useIssue, zone } from "./query";
import type { Allocation, Entry } from "./types";
import { Loading, Problem, useCopy } from "./ui";
import { useWarmLessons } from "./warmLessons";

const WorkedExample = lazy(() => import("./WorkedExample"));
/** `languages`: course id -> course language, so topic titles hyphenate by their own rules. */
export function Today({
  cid,
  go,
  languages,
}: {
  cid?: string;
  go: Go;
  languages?: Record<string, string>;
}) {
  const c = useCopy();
  const plan = usePlan();
  if (!plan.data || plan.error) return <Loading query={plan} />;
  const courses = plan.data.courses.filter((x) => !cid || x.course_id === cid);
  return (
    <section className="study today">
      <h2 className={cid ? "visually-hidden" : undefined}>{c("Today", "Heute")}</h2>
      {courses.map((day) => (
        <section className="study plan-day" key={day.course_id}>
          <Next
            key={JSON.stringify(day.next_action)}
            day={day}
            global={!cid}
            go={go}
            refresh={plan.refetch}
            date={plan.data.date}
            fresh={!plan.isFetching}
            lang={languages?.[day.course_id]}
          />
        </section>
      ))}
      {!courses.length && cid && (
        <button onClick={() => go({ view: "materials", courseId: cid })}>
          {c("Open materials", "Materialien öffnen")}
        </button>
      )}
      {(!cid || !courses.length) && (
        <PlanSets date={plan.data.date} courses={courses} cid={cid} go={go} />
      )}
    </section>
  );
}

function Next({
  day,
  global,
  go,
  refresh,
  date,
  fresh,
  lang,
}: {
  day: Allocation;
  global: boolean;
  go: Go;
  refresh: () => unknown;
  date: string;
  fresh: boolean;
  lang?: string;
}) {
  const c = useCopy(),
    text = usePlanText();
  const { course_id: cid, next_action: action, waiting } = day;
  const describe = useEntryText();
  const issue = useIssue(cid, go);
  useWarmLessons(cid, day.entries);
  const [example, show] = useState(false);
  const more = useMutation({
    mutationFn: () =>
      write<{ entries: Entry[]; available: number }>("/study/today/more", {
        course_id: cid,
        timezone: zone(),
        minutes: 30,
      }),
    onSuccess: (result) => {
      if (!result.entries.length) void refresh();
    },
  });
  const exam = useMutation({
    mutationFn: (e: Entry) =>
      write<{ mock_id: string }>(study(cid) + "/mocks", { entry_id: e.entry_id, timezone: zone() }),
    onSuccess: (m) => go({ view: "mock", courseId: cid, mockId: m.mock_id }),
  });
  const entry = action?.beyond_today
    ? more.data?.entries[0]
    : [...day.entries, ...day.pending].find((x) => x.entry_id === action?.entry_id);
  const materials = () => go({ view: "materials", courseId: cid });
  const step = {
    rate_confidence: c("Continue: rate your confidence", "Weiter: Sicherheit einschätzen"),
    reveal: c("Continue: see the solution", "Weiter: Lösung ansehen"),
    self_mark: c("Continue: mark your answer", "Weiter: Antwort bewerten"),
    correct: c("Continue: correct your answer", "Weiter: Antwort korrigieren"),
  };
  function start(e: Entry) {
    if (e.text.code === "learn_lesson" && e.item_id)
      return go({
        view: "lesson",
        courseId: cid,
        conceptId: e.concept_ids[0],
        practice: { entryId: e.entry_id, itemId: e.item_id },
      });
    if (e.kind === "lesson")
      return go({ view: "lesson", courseId: cid, conceptId: e.concept_ids[0] });
    if (e.kind === "mock") return exam.mutate(e); // the plan's own problems, no setup
    if (e.kind === "sealed_mock") return go({ view: "course", courseId: cid, tab: "exam" });
    if (e.kind === "error_review" && !e.mode)
      return go({ view: "attempt", courseId: cid, attemptId: e.attempt_ids[0] });
    if (e.mode && !setMode(e.mode))
      issue.mutate({ item_id: e.item_id ?? undefined, mode: e.mode, entry_id: e.entry_id });
  }
  const [heading, reason] = entry ? describe(entry) : [];
  const resume = action?.kind === "attempt" || action?.kind === "set";
  const label =
    action?.kind === "set"
      ? action.mock_id
        ? c("Resume exam", "Prüfung fortsetzen")
        : c("Resume worksheet", "Aufgabenblatt fortsetzen")
      : action?.kind === "attempt"
        ? entry?.stage
          ? step[entry.stage]
          : c("Resume", "Fortsetzen")
        : entry?.kind === "placement"
          ? c("Start check", "Einstufung starten")
          : entry?.kind === "lesson" || entry?.text.code === "learn_lesson"
            ? c("Read lesson", "Lektion lesen")
            : entry?.kind === "mock"
              ? c("Start exam", "Prüfung starten")
              : entry?.kind === "sealed_mock"
                ? c("Open exams", "Prüfungen öffnen")
                : entry?.worked_example_item_id
                  ? c("Study example", "Beispiel ansehen")
                  : c("Start practice", "Übung starten");
  function launch() {
    if (action?.mock_id) return go({ view: "mock", courseId: cid, mockId: action.mock_id });
    if (action?.worksheet_id) return go({ view: "worksheet", worksheetId: action.worksheet_id });
    if (action?.attempt_id)
      return go({ view: "attempt", courseId: cid, attemptId: action.attempt_id });
    if (entry?.worked_example_item_id) return show(true);
    if (entry) start(entry);
  }
  // "Next step" on a result goes straight into the next planned question or lesson (a worked
  // example opens here). A break (re-entry), exam, set or the end of today's work shows here.
  const direct =
    action?.kind === "entry" &&
    !action.beyond_today &&
    !action.attempt_id &&
    !day.reentry &&
    entry &&
    !["mock", "sealed_mock", "error_review"].includes(entry.kind);
  useEffect(() => {
    if (fresh && takeContinue(cid) && direct) launch(); // as if Start were pressed
  });
  const below = (
    <>
      <PlanDetails day={day} go={go} entries={more.data?.entries} />
      {!global && <PlanSets date={date} courses={[day]} cid={cid} go={go} />}
    </>
  );
  if (!action && waiting)
    return (
      <>
        <div className="study placement">
          <h3>{global ? day.title : c("No practice due", "Keine Übung fällig")}</h3>
          <p>
            {
              text({
                code: waiting.code,
                params: { until: waiting.until ?? "", on: waiting.on ?? "" },
              })[0]
            }
          </p>
          {waiting.code === "needs_problems" && (
            <button onClick={materials}>{c("Open materials", "Materialien öffnen")}</button>
          )}
          {waiting.code === "paused" && (
            <button onClick={() => go({ view: "course-settings", courseId: cid })}>
              {c("Change daily time", "Tägliche Zeit ändern")}
            </button>
          )}
        </div>
        {below}
      </>
    );
  if (action?.kind === "setup")
    return (
      <>
        <div className="study placement">
          <h3>{global ? day.title : c("Prepare your course", "Kurs vorbereiten")}</h3>
          <p>
            {c(
              "Add your materials so LecturePilot can choose the first question.",
              "Füge deine Materialien hinzu, damit LecturePilot die erste Aufgabe auswählen kann.",
            )}
          </p>
          <button className="primary-button" onClick={materials}>
            {c("Open materials", "Materialien öffnen")}
          </button>
        </div>
        {below}
      </>
    );
  if (action?.beyond_today && !entry)
    return (
      <>
        <div className="study placement">
          <h3>
            {global ? day.title : c("Today’s work is complete", "Das heutige Pensum ist geschafft")}
          </h3>
          <p>
            {c(
              "You can stop here. Another question is ready if you want to continue.",
              "Du kannst hier aufhören. Eine weitere Aufgabe ist bereit.",
            )}
          </p>
          <button
            className="primary-button"
            disabled={more.isPending}
            onClick={() => more.mutate()}
          >
            {c("Keep going", "Weitermachen")}
          </button>
          <Problem error={more.error} />
        </div>
        {below}
      </>
    );
  if (!action || (!resume && !entry))
    return (
      <>
        <div role="alert">
          {c("The plan changed.", "Der Plan hat sich geändert.")}{" "}
          <button onClick={() => refresh()}>{c("Refresh", "Aktualisieren")}</button>
        </div>
        {below}
      </>
    );
  const bar = !example && (
    <StartBar day={day} disabled={issue.isPending || exam.isPending} start={launch} label={label} />
  );
  return (
    <>
      <div className="study plan-content">
        {global && <h3>{day.title}</h3>}
        <PlanHero day={day} global={global} entry={entry} title={heading ?? label} lang={lang}>
          {day.reentry && entry?.kind === "reentry" ? (
            <p>
              {c(
                "Welcome back. Start with a short recall after " +
                  day.reentry.days_away +
                  " days away.",
                "Willkommen zurück. Nach " +
                  day.reentry.days_away +
                  " Tagen Pause geht es mit einer kurzen Wiederholung los.",
              )}
            </p>
          ) : (
            reason && <p>{reason}</p>
          )}
        </PlanHero>
        {example && entry?.worked_example_item_id && (
          <Suspense>
            <WorkedExample
              cid={cid}
              itemId={entry.worked_example_item_id}
              start={() => start(entry)}
              disabled={issue.isPending}
            />
          </Suspense>
        )}
        <IssueProblem error={issue.error} cid={cid} go={go} />
        <Problem error={exam.error} retry={() => refresh()} />
        {global && bar /* home: the next action sits right under its card, above the fold */}
        {below}
      </div>
      {!global && bar}
    </>
  );
}
