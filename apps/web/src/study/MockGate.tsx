import { useEffect } from "react";
import type { Go } from "../shell/appRoute";
import { study } from "./api";
import type { Mock } from "./attemptTypes";
import { useRead } from "./query";
import { Loading, useCopy } from "./ui";

type ExamSummary = Pick<
  Mock,
  | "mock_id"
  | "kind"
  | "delivery"
  | "timed"
  | "submitted_at"
  | "finished_at"
  | "started_at"
  | "ends_at"
> & { now?: string };
export function useExams(cid: string) {
  const query = useRead<{ mocks: ExamSummary[] }>(study(cid) + "/mocks");
  const { refetch } = query;
  const open = query.data?.mocks.filter((m) => !m.submitted_at && !m.finished_at);
  const blocked = open?.find((m) => m.timed || m.kind === "sealed");
  useEffect(() => {
    function refresh() {
      void refetch();
    }
    window.addEventListener("focus", refresh);
    const timer =
      blocked?.ends_at && blocked.now && Date.parse(blocked.ends_at) > Date.parse(blocked.now)
        ? setTimeout(refresh, Date.parse(blocked.ends_at) - Date.parse(blocked.now) + 500)
        : undefined;
    return () => {
      window.removeEventListener("focus", refresh);
      clearTimeout(timer);
    };
  }, [refetch, blocked]);
  return { query, open, blocked, available: !!query.data && !query.error && !blocked };
}
export function MockGate({
  cid,
  go,
  gate,
}: {
  cid: string;
  go: Go;
  gate: ReturnType<typeof useExams>;
}) {
  const c = useCopy();
  if (!gate.blocked) return <Loading query={gate.query} />;
  const mockId = gate.blocked.mock_id;
  return (
    <div role="status" className="row">
      {c(
        "Tutor and lessons are paused during this exam.",
        "Tutor und Lektionen sind während dieser Prüfung gesperrt.",
      )}
      <button onClick={() => go({ view: "mock", courseId: cid, mockId })}>
        {c("Resume exam", "Prüfung fortsetzen")}
      </button>
    </div>
  );
}
