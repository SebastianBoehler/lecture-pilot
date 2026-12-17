import type { Go } from "../shell/appRoute";
import type { useReview } from "./review";
import { QuestionJump } from "./QuestionJump";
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
  review,
  go,
}: {
  cid: string;
  results: Attempt[];
  index: number;
  select: (index: number) => void;
  paper?: boolean;
  review: ReturnType<typeof useReview>;
  go?: Go;
}) {
  const c = useCopy();
  const current = results[index];
  const { rows, open } = review;
  const next = open.find((i) => i > index) ?? open.find((i) => i < index);
  return (
    <aside className="study study-margin">
      <h3>
        {c("Review", "Nachbesprechung")} {index + 1} {c("of", "von")} {results.length}
      </h3>
      <p>
        {c("Needs review", "Zu prüfen")} · {open.length} / {results.length}
      </p>
      {next !== undefined && (
        <button onClick={() => select(next)}>
          {c("Next answer to review", "Nächste Antwort prüfen")}
        </button>
      )}
      <QuestionJump
        label={c("Review questions", "Aufgaben prüfen")}
        index={index}
        select={select}
        statuses={rows.map((row) => row.status)}
      />
      {!current.worksheet_id && <Report key={current.item.id} cid={cid} itemId={current.item.id} />}
      {paper && (
        <small>
          {c(
            "Self-grades are not verified until confirmed independently.",
            "Selbstbewertungen benötigen eine unabhängige Bestätigung.",
          )}
        </small>
      )}
      {go && (
        <div className="row">
          <button onClick={() => go({ view: "course", courseId: cid, tab: "progress" })}>
            {c("View progress", "Fortschritt ansehen")}
          </button>
          <button onClick={() => go({ view: "course", courseId: cid, tab: "today" })}>
            {c("Back to Today", "Zurück zu Heute")}
          </button>
        </div>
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
