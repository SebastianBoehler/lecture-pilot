import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { write } from "./api";
import { Problem, useCopy } from "./ui";

/** "Explain differently": the learner says what was hard, and the lesson is rewritten for
 * them. Kept as a course note (on by default), it also shapes later lessons and the tutor. */
export function LessonRewrite({ path, done }: { path: string; done: () => void }) {
  const c = useCopy();
  const field = useId();
  const [open, setOpen] = useState(false);
  const [request, setRequest] = useState("");
  const [keep, setKeep] = useState(true);
  const rewrite = useMutation({
    mutationFn: () => {
      const text = request.trim();
      return write(path + "/regenerate", { request: text, remember: keep && !!text });
    },
    onSuccess: done,
  });
  if (!open)
    return (
      <button onClick={() => setOpen(true)}>{c("Explain differently", "Anders erklären")}</button>
    );
  return (
    <form
      className="lesson-rewrite"
      onSubmit={(event) => {
        event.preventDefault();
        rewrite.mutate();
      }}
    >
      <label htmlFor={field}>
        {c("What was hard to follow?", "Was war schwer nachzuvollziehen?")}
      </label>
      <textarea
        id={field}
        rows={3}
        maxLength={240}
        autoFocus
        value={request}
        onChange={(event) => setRequest(event.target.value)}
        placeholder={c(
          "e.g. I haven't worked with integrals yet. Explain them step by step first.",
          "z. B. Ich hatte noch keine Integrale. Erklär sie zuerst Schritt für Schritt.",
        )}
      />
      <label className="check">
        <input type="checkbox" checked={keep} onChange={(event) => setKeep(event.target.checked)} />
        {c(
          "Remember this for my other lessons and the tutor",
          "Für meine anderen Lektionen und den Tutor merken",
        )}
      </label>
      <div className="row">
        <button className="primary-button" disabled={rewrite.isPending}>
          {c("Rewrite lesson", "Lektion neu schreiben")}
        </button>
        <button type="button" onClick={() => setOpen(false)}>
          {c("Cancel", "Abbrechen")}
        </button>
      </div>
      <Problem error={rewrite.error} />
    </form>
  );
}
