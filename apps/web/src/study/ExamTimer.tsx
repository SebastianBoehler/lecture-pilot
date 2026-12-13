import { useState, useEffect } from "react";
import { useCopy } from "./ui";
import type { Mock } from "./attemptTypes";

export function deadlineReached({ now, ends_at }: Pick<Mock, "now" | "ends_at">) {
  return !!ends_at && Date.parse(now) >= Date.parse(ends_at);
}
function sample(now: string) {
  const time = Date.parse(now);
  return { now, time, offset: time - Date.now() };
}

export function useSeconds({ now, ends_at }: Pick<Mock, "ends_at" | "now">) {
  const [clock, setClock] = useState(() => sample(now));
  if (clock.now !== now) setClock(sample(now));
  const left = ends_at ? Math.max(0, Math.ceil((Date.parse(ends_at) - clock.time) / 1000)) : null;
  const running = left !== null && left > 0;
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(
      () => setClock((prev) => ({ ...prev, time: Date.now() + prev.offset })),
      500,
    );
    return () => clearInterval(timer);
  }, [running]);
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
