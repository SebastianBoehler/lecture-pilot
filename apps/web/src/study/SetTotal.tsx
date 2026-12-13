import type { Mock } from "./attemptTypes";
import { useCopy } from "./ui";

export function SetTotal({ summary }: { summary: Mock["summary"] }) {
  const c = useCopy();
  if (!summary || summary.withheld) return null;
  if (summary.unresolved_items > 0)
    return (
      <p role="status">
        {c(
          "Result incomplete. Review the outstanding answers.",
          "Ergebnis unvollständig. Prüfe die offenen Antworten.",
        )}{" "}
        ({summary.unresolved_items})
      </p>
    );
  return (
    <p>
      {c("Total", "Gesamt")} · {summary.score} / {summary.max_score} · {c("Verified", "Bestätigt")}{" "}
      {summary.verified_score} · {c("Self-graded", "Selbst bewertet")} {summary.self_graded_score}
    </p>
  );
}
