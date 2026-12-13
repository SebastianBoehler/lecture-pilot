import { useState } from "react";
import { gradePending, browserGradesPending, useJob } from "./query";
import { id, study } from "./api";
import { Loading, Problem, useCopy } from "./ui";
import { ExamSetup } from "./ExamSetup";
import { Results } from "./ExamResults";
import { deadlineReached } from "./ExamTimer";
import { BrowserExam } from "./BrowserExam";
import { Paper } from "./Paper";
import type { Mock } from "./attemptTypes";
import type { Go } from "../shell/appRoute";

type Props = { cid: string; mid?: string; go: Go };
export default function Exam({ cid, mid, go }: Props) {
  if (!mid) return <ExamSetup cid={cid} go={go} />;
  return <Session cid={cid} go={go} path={study(cid) + "/mocks/" + id(mid)} />;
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
  if (!m.items.length && !m.submitted_at)
    return (
      <p role="alert">
        {c("This exam has no questions.", "Diese Prüfung enthält keine Aufgaben.")}
      </p>
    );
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
          <Results
            refresh={query.refetch}
            summary={m.summary}
            cid={cid}
            results={m.results ?? []}
            go={go}
          />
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
