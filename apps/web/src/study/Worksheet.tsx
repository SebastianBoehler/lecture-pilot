import type { Go } from "../shell/appRoute";
import { id } from "./api";
import { useJob } from "./query";
import { Loading, useCopy } from "./ui";
import { Paper, type PaperView } from "./Paper";
export default function Worksheet({ wid, go }: { wid: string; go: Go }) {
  const c = useCopy();
  const path = "/study/worksheets/" + id(wid);
  const query = useJob<PaperView>(
    path,
    (m) => !!m.results?.some((x) => x.grade?.status === "pending"),
  );
  if (!query.data) return <Loading query={query} />;
  const cid = query.data.course_id;
  return (
    <>
      <Paper
        go={go}
        path={path}
        paper={query.data}
        refresh={query.refetch}
        error={query.error}
        worksheet
      />
      <button
        className="secondary-button"
        onClick={() => go({ view: "course", courseId: cid, tab: "today" })}
      >
        {c("Return to plan", "Zurück zum Plan")}
      </button>
    </>
  );
}
