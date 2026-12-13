import type { Evidence, Facet } from "./types";
import { useCopy } from "./ui";

export const EVIDENCE_STATES: Evidence[] = [
  "untested",
  "needs_work",
  "supported",
  "independent_once",
  "demonstrated_after_delay",
  "relearning",
];
export function useFacets() {
  const c = useCopy();
  return {
    recall: c("Recall", "Abruf"),
    explain: c("Explanation", "Erklären"),
    apply: c("Application", "Anwendung"),
    transfer: c("Transfer", "Übertragung"),
    discriminate: c("Distinguishing concepts", "Begriffe unterscheiden"),
    unknown: c("Skill not specified", "Fähigkeit nicht angegeben"),
  } satisfies Record<Facet, string>;
}
export function useEvidence() {
  const c = useCopy();
  const labels = {
    untested: c("Untested", "Ungeprüft"),
    needs_work: c("Needs work", "Übung nötig"),
    supported: c("With help", "Mit Hilfe"),
    independent_once: c("Recalled unaided", "Selbstständig abgerufen"),
    demonstrated_after_delay: c("Recalled after a break", "Mit Abstand abgerufen"),
    relearning: c("Relearning", "Erneut lernen"),
  };
  return (state: Evidence, passes: number) =>
    state === "demonstrated_after_delay" && passes >= 2
      ? c("Mastered", "Beherrscht")
      : labels[state];
}
