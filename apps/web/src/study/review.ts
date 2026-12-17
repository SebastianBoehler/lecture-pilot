import type { Attempt, Mock } from "./attemptTypes";
import { useCopy } from "./ui";

type Row = { status: string; action?: string; needsReview?: boolean };

export function useReview(results: Attempt[], summary: Mock["summary"]) {
  const c = useCopy();
  const unresolved = new Set(summary && !summary.withheld ? summary.unresolved_item_ids : []);
  const rows = results.map((a): Row => {
    const g = a.grade;
    if (a.self_mark === "pending" || g?.withheld)
      return { status: c("Unmarked", "Offen"), needsReview: true };
    if (!g || g.status === "pending") return { status: c("Grading…", "Bewertung läuft…") };
    if (g.disputed)
      return {
        status: c("Disputed", "Angefochten"),
        action: c("Resolve dispute", "Einspruch klären"),
        needsReview: true,
      };
    if (g.status === "failed" || (g.status === "none" && !a.paper))
      return {
        status: c("Grading failed", "Bewertung fehlgeschlagen"),
        action: c("Review and retry grading", "Bewertung prüfen und erneut versuchen"),
        needsReview: true,
      };
    if (g.uncertain || unresolved.has(a.item.id))
      return {
        status: c("Unverified", "Unbestätigt"),
        action: g.dispute_allowed ? c("Review grade", "Bewertung prüfen") : undefined,
        needsReview: g.dispute_allowed,
      };
    if (a.correction_allowed && !a.correction)
      return {
        status: c("Correction open", "Korrektur offen"),
        action: c("Correct this answer", "Antwort korrigieren"),
        needsReview: true,
      };
    if (a.correction)
      return a.correction.success
        ? { status: c("Corrected", "Korrigiert") }
        : {
            status:
              a.correction.success === false
                ? c("Still incorrect", "Noch fehlerhaft")
                : c("Correction submitted", "Korrektur abgegeben"),
            action: c("Review correction", "Korrektur ansehen"),
            needsReview: a.correction_allowed,
          };
    if (a.self_mark === "skipped") return { status: c("Skipped", "Übersprungen") };
    return { status: a.self_mark === "saved" ? c("Marked", "Bewertet") : c("Checked", "Geprüft") };
  });
  const open = rows.flatMap((row, i) => (row.needsReview ? [i] : []));
  const pending = results.findIndex((a) => a.self_mark === "pending");
  return { rows, open, first: pending >= 0 ? pending : (open[0] ?? 0) };
}
