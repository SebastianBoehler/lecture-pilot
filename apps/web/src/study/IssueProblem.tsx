import { hasApiCode } from "../shared/apiRequest";
import { routePath, type Go } from "../shell/appRoute";
import { Problem, useCopy } from "./ui";

export function IssueProblem({ error, cid, go }: { error: Error | null; cid: string; go: Go }) {
  const c = useCopy();
  if (!hasApiCode(error, 409, "attempt_open_elsewhere") || !error.attemptId)
    return <Problem error={error} />;
  const target = { view: "attempt", courseId: cid, attemptId: error.attemptId } as const;
  const context =
    error.mode === "lesson"
      ? c("in a lesson", "in einer Lektion")
      : error.mode === "worksheet"
        ? c("on a worksheet", "auf einem Aufgabenblatt")
        : error.mode === "mock" || error.mode === "sealed_mock"
          ? c("in an exam", "in einer Prüfung")
          : c("as practice", "als Übung");
  return (
    <p role="alert">
      {c(
        "You have this question open " + context + ".",
        "Du hast diese Aufgabe " + context + " geöffnet.",
      )}{" "}
      <a
        href={routePath(target)}
        onClick={(e) => {
          if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
          e.preventDefault();
          go(target);
        }}
      >
        {c("Finish it there", "Dort abschließen")}
      </a>
    </p>
  );
}
