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
> & { now: string; gating: boolean; exam_conditions_until?: string | null };
export function useExams(cid: string) {
  const query = useRead<{
    mocks: ExamSummary[];
    reserved_paper: "none" | "available" | "open" | "used";
  }>(study(cid) + "/mocks");
  const { refetch } = query;
  const open = query.data?.mocks.filter((m) => !m.submitted_at && !m.finished_at);
  const blocked = open?.find((m) => m.gating);
  useEffect(() => {
    function refresh() {
      void refetch();
    }
    window.addEventListener("focus", refresh);
    const timer = blocked?.exam_conditions_until
      ? setTimeout(
          refresh,
          Math.max(500, Date.parse(blocked.exam_conditions_until) - Date.parse(blocked.now) + 250),
        )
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
