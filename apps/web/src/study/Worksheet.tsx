import { lazy, Suspense, useState } from "react";
import type { Go } from "../shell/appRoute";
import { id } from "./api";
import { browserGradesPending, gradePending, useJob } from "./query";
import { Loading, useCopy } from "./ui";
import { Paper } from "./Paper";
import { BrowserExam } from "./BrowserExam";
import { Results } from "./ExamResults";
import type { WorksheetView } from "./attemptTypes";

const WorkedExample = lazy(() => import("./WorkedExample"));

export default function Worksheet({ wid, go }: { wid: string; go: Go }) {
  const c = useCopy();
  const path = "/study/worksheets/" + id(wid);
  const query = useJob<WorksheetView>(path, (m) =>
    m.delivery === "paper"
      ? !!m.results?.some(gradePending)
      : !!m.submitted_at && browserGradesPending(m.results),
  );
  const [unsaved, report] = useState<number[]>([]);
  const sheet = query.data;
  if (!sheet) return <Loading query={query} />;
  const cid = sheet.course_id;
  const back = (
    <button
      className="secondary-button"
      onClick={() => go({ view: "course", courseId: cid, tab: "today" })}
    >
      {c("Return to plan", "Zurück zum Plan")}
    </button>
  );
  if (sheet.delivery === "paper")
    return (
      <>
        <Paper
          go={go}
          path={path}
          paper={sheet}
          refresh={query.refetch}
          error={query.error}
          worksheet
        />
        {back}
      </>
    );
  if (sheet.submitted_at)
    return (
      <section className="study">
        <Results
          title={c("Worksheet results", "Ergebnis des Aufgabenblatts")}
          refresh={query.refetch}
          summary={sheet.summary}
          cid={cid}
          results={sheet.results ?? []}
          go={go}
        />
        {back}
      </section>
    );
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
      {sheet.worked_example_ids.length > 0 && (
        <details className="study line">
          <summary>
            {c("Worked examples to study first", "Lösungsbeispiele zum Einstieg")} ·{" "}
            {sheet.worked_example_ids.length}
          </summary>
          <Suspense>
            {sheet.worked_example_ids.map((example) => (
              <WorkedExample key={example} cid={cid} itemId={example} />
            ))}
          </Suspense>
        </details>
      )}
      <BrowserExam
        path={path}
        mock={sheet}
        report={report}
        waitForSubmission={() => void query.refetch()}
        worksheet
      />
      {back}
    </>
  );
}
