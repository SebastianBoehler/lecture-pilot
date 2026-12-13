import { useConfidenceGate } from "./query";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useVersionUpdateActivity } from "../shell/VersionUpdateBoundary";
import { multipart, write } from "./api";
import { useCopy, Problem } from "./ui";
import { AnswerEditor, hasAnswer, Text } from "./AnswerEditor";
import { levels, type Attempt, type Help, type HelpLevel } from "./attemptTypes";
import { Consent } from "./Consent";
import { useDraft } from "./drafts";

export function ResponseForm({
  attempt: a,
  path,
  disabled,
  helpAllowed,
  commit,
}: {
  attempt: Attempt;
  path: string;
  disabled: boolean;
  helpAllowed: boolean;
  commit: (data: FormData) => void;
}) {
  const c = useCopy();
  const {
    current: draft,
    change,
    ink,
    onInk,
    key,
    loading,
    error,
    restoreError,
    retry,
  } = useDraft(path);
  const [confirm, setConfirm] = useState<"hint" | "skip" | null>(null);
  const client = useQueryClient();
  const hint = useMutation({
    onError: useConfidenceGate(path),
    mutationFn: (level: HelpLevel) => write<Help>(path + "/help", { level }),
    onSuccess: (h) => {
      client.setQueryData([path], {
        ...a,
        assisted: true,
        help: [...a.help, h],
        help_used: [...a.help_used, h.level],
      });
      setConfirm(null);
    },
  });
  const next = levels.find((l) => !a.help_used.includes(l));
  const labels = {
    prompt: c("Get a hint", "Hinweis erhalten"),
    cue: c("Show cue", "Denkanstoß anzeigen"),
    sibling_worked_example: c("Related worked example", "Ähnliches Lösungsbeispiel"),
    worked_step: c("Show worked step", "Lösungsschritt zeigen"),
  };
  useVersionUpdateActivity(hasAnswer(draft) || disabled || ink);
  const box = useRef<HTMLFieldSetElement>(null);
  useEffect(() => {
    // With a keyboard at hand, typing starts at once; touch screens keep their keyboard closed.
    const idle = !document.activeElement || document.activeElement === document.body;
    if (loading || !idle || !window.matchMedia?.("(hover: hover)").matches) return;
    const order = [
      "input[type=radio]:checked",
      "input[type=radio]",
      "input:not([type])",
      "textarea",
    ];
    for (const selector of order) {
      const field = box.current?.querySelector<HTMLElement>(selector);
      if (field) return field.focus(); // the answer itself first, optional working last
    }
  }, [loading]);
  const needsChoice = a.item.form === "mcq" && a.variant !== "without_choices";
  const canCommit = hasAnswer(draft) && !ink && (!needsChoice || !!draft.choice);
  const send = () => commit(multipart(draft, a.attempt_id));
  const mac = /Mac|iPhone|iPad/.test(navigator.platform);
  useEffect(() => {
    // Ctrl/Cmd+Enter commits from the answer or the page itself (focus drops to the body after
    // moving an ordering step); the tutor's own text box keeps its Enter.
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Enter" || !(event.metaKey || event.ctrlKey)) return;
      const target = event.target as Node;
      if (target !== document.body && !box.current?.contains(target)) return;
      event.preventDefault();
      if (canCommit && !disabled) send();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });
  return (
    <fieldset ref={box} disabled={disabled || hint.isPending || loading}>
      <AnswerEditor
        item={a.item}
        variant={a.variant}
        draft={draft}
        onChange={change}
        draftKey={key}
        onInk={onInk}
      />
      <Problem error={restoreError} retry={retry} />
      {error && <p role="alert">{error}</p>}
      {ink && (
        <p role="status">
          {c(
            "Attach or clear your handwriting before committing.",
            "Hänge vor der Abgabe deine Handschrift an oder lösche sie.",
          )}
        </p>
      )}
      <div className="row">
        <button
          className="primary-button"
          disabled={!canCommit}
          aria-keyshortcuts="Control+Enter Meta+Enter"
          onClick={send}
        >
          {c("Commit answer", "Antwort abgeben")}
          <kbd aria-hidden="true">{mac ? "⌘ ↵" : "Ctrl ↵"}</kbd>
        </button>
        {!confirm && (
          <button disabled={ink} onClick={() => setConfirm("skip")}>
            {c("I don't know", "Weiß ich nicht")}
          </button>
        )}
        {helpAllowed && next && !confirm && (
          <button onClick={() => setConfirm("hint")}>{labels[next]}</button>
        )}
      </div>
      {confirm && (
        <div className="row">
          {confirm === "skip" ? (
            <>
              <span>
                {c(
                  "Show the solution? This counts as not solved, so the question comes back tomorrow.",
                  "Lösung zeigen? Das zählt als nicht gelöst, die Frage kommt morgen wieder.",
                )}
                {hasAnswer(draft) &&
                  c(" Your draft is not kept.", " Dein Entwurf wird nicht gespeichert.")}
              </span>
              <button
                className="primary-button"
                disabled={ink}
                onClick={() =>
                  commit(multipart({ images: [], could_not_start: true }, a.attempt_id))
                }
              >
                {c("Show solution", "Lösung zeigen")}
              </button>
            </>
          ) : (
            helpAllowed && next && <Consent accept={() => hint.mutate(next)} />
          )}
          <button onClick={() => setConfirm(null)}>{c("Cancel", "Abbrechen")}</button>
        </div>
      )}
      {a.help.map((h, i) => (
        <Text key={i} text={h.content_markdown} />
      ))}
      <Problem error={hint.error} />
    </fieldset>
  );
}
