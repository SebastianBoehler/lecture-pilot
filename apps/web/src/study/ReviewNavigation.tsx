import { useMutation } from "@tanstack/react-query";
import { useCopy, Problem } from "./ui";
import { id, knowledge, write } from "./api";
import type { Attempt } from "./attemptTypes";
export function ReviewNavigation({
  cid,
  results,
  index,
  select,
  paper = false,
  unresolved,
}: {
  cid: string;
  results: Attempt[];
  index: number;
  select: (index: number) => void;
  paper?: boolean;
  unresolved?: string[];
}) {
  const c = useCopy();
  const current = results[index];
  return (
    <aside className="study study-margin">
      <h3>
        {c("Review", "Nachbesprechung")} {index + 1} {c("of", "von")} {results.length}
      </h3>
      <nav className="exam-jump" aria-label={c("Review questions", "Aufgaben prüfen")}>
        {results.map((a, i) => (
          <button
            key={a.attempt_id}
            aria-current={index === i ? "step" : undefined}
            onClick={() => select(i)}
          >
            {c("Question", "Aufgabe")} {i + 1}
            <span>
              {a.self_mark === "pending"
                ? c("Unmarked", "Offen")
                : unresolved?.includes(a.item.id)
                  ? c("Needs review", "Prüfen")
                  : a.self_mark === "skipped"
                    ? c("Skipped", "Übersprungen")
                    : c("Marked", "Bewertet")}
            </span>
          </button>
        ))}
      </nav>
      {!current.worksheet_id && <Report key={current.item.id} cid={cid} itemId={current.item.id} />}
      {paper && (
        <small>
          {c(
            "Self-grades are not verified until confirmed independently.",
            "Selbstbewertungen benötigen eine unabhängige Bestätigung.",
          )}
        </small>
      )}
    </aside>
  );
}

function Report({ cid, itemId }: { cid: string; itemId: string }) {
  const c = useCopy();
  const flag = useMutation({
    mutationFn: (reason: string) =>
      write(knowledge(cid) + "/items/" + id(itemId) + "/flag", { reason }),
  });
  return (
    <>
      <button
        disabled={flag.isPending || flag.isSuccess}
        onClick={() => {
          const reason = window
            .prompt(
              c(
                "Reporting removes this question’s evidence. What is wrong?",
                "Beim Melden entfallen Nachweise für diese Aufgabe. Was stimmt nicht?",
              ),
            )
            ?.trim();
          if (reason) flag.mutate(reason);
        }}
      >
        {flag.isSuccess
          ? c("Question reported", "Aufgabe gemeldet")
          : c("Report question", "Aufgabe melden")}
      </button>
      <Problem error={flag.error} />
    </>
  );
}
