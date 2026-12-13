import { useState, useEffect } from "react";
import { useCopy } from "./ui";
import type { Mock } from "./attemptTypes";

export function useSeconds({ now, ends_at }: Pick<Mock, "ends_at" | "now">) {
  const [start] = useState(() => performance.now());
  const [elapsed, setElapsed] = useState(0);
  const left = ends_at
    ? Math.max(0, Math.ceil((Date.parse(ends_at) - Date.parse(now) - elapsed) / 1000))
    : null;
  const running = left !== null && left > 0;
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setElapsed(performance.now() - start), 500);
    return () => clearInterval(timer);
  }, [running, start]);
  return left;
}
export function ExamTimer({ left }: { left: number | null }) {
  const c = useCopy();
  if (left === null) return null;
  return (
    <strong className="timer" role="timer">
      {c("Remaining", "Verbleibend")} · {Math.floor(left / 60)}:{String(left % 60).padStart(2, "0")}
    </strong>
  );
}
