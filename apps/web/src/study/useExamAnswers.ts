import { useEffect, useRef, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { emptyDraft, hasAnswer } from "./AnswerEditor";
import { hasInk } from "./drafts";
import { id, multipart, write } from "./api";
import type { ExamSet, Answer, Draft } from "./attemptTypes";
import { useCopy } from "./ui";

type Work = {
  draft: Draft;
  keep: string[];
  ink: boolean;
  status: "saved" | "saving" | "failed" | "blank";
  error?: Error;
};
type Change = { key: string; work: Work };
type Waiting = { timer: number; send: () => void };

function flush(waiting: Map<string, Waiting>) {
  for (const { send } of waiting.values()) send();
}

export function useExamAnswers(path: string, mock: ExamSet) {
  const c = useCopy();
  const url = (key: string) => path + "/answers/" + id(key);
  const draftKey = (key: string) => "study:" + url(key);
  const [all, setAll] = useState<Record<string, Work>>(() =>
    Object.fromEntries(
      mock.items.map(({ id: key }) => {
        const answer = mock.answers[key];
        return [
          key,
          {
            draft: { ...emptyDraft(), ...answer, images: [] },
            keep: answer?.images ?? [],
            ink: hasInk(draftKey(key)),
            status: answer ? "saved" : "blank",
          },
        ];
      }),
    ),
  );
  const waiting = useRef(new Map<string, Waiting>());
  useEffect(() => {
    const edits = waiting.current;
    return () => flush(edits);
  }, []);
  const pending = useRef(new Map<string, Promise<void>>());
  const uploaded = useRef(new WeakMap<File, string>());
  const latest = useRef(new Map<string, Work>());
  function patch(key: string, changes: Partial<Work>) {
    setAll((prev) => ({ ...prev, [key]: { ...prev[key], ...changes } }));
  }
  const save = useMutation({
    scope: { id: path },
    mutationFn: async ({ key, work }: Change) => {
      if (latest.current.get(key) !== work) return;
      const { draft, keep } = work;
      const refs = [...keep],
        images: File[] = [];
      for (const file of draft.images) {
        const ref = uploaded.current.get(file);
        if (ref) refs.push(ref);
        else images.push(file);
      }
      const form = multipart({ ...draft, images }, crypto.randomUUID());
      form.set("keep_images", JSON.stringify(refs));
      const saved = await write<Answer>(url(key), form, "PUT");
      if (images.length) {
        if (saved?.images.length !== refs.length + images.length)
          throw Error(c("Missing saved photo references.", "Gespeicherte Fotoreferenzen fehlen."));
        images.forEach((file, i) => uploaded.current.set(file, saved.images[refs.length + i]));
      }
    },
    onSuccess: (_data, { key, work }) => {
      if (latest.current.get(key) === work) patch(key, { status: "saved" });
    },
    onError: (error, { key, work }) => {
      if (latest.current.get(key) === work) patch(key, { status: "failed", error });
    },
  });
  function edit(key: string, draft: Draft, keep = all[key].keep) {
    const work: Work = { ...all[key], draft, keep, status: "saving", error: undefined };
    latest.current.set(key, work);
    patch(key, { draft, keep, status: "saving", error: undefined });
    const edits = waiting.current;
    const previous = edits.get(key);
    if (previous) window.clearTimeout(previous.timer);
    function send() {
      window.clearTimeout(edits.get(key)?.timer);
      edits.delete(key);
      const promise = save.mutateAsync({ key, work });
      void promise.catch(() => {});
      pending.current.set(key, promise);
    }
    const last = all[key].draft;
    if (draft.markdown !== last.markdown || draft.numeric !== last.numeric)
      edits.set(key, { timer: window.setTimeout(send, 250), send });
    else send();
  }
  async function settle() {
    flush(waiting.current);
    const results = await Promise.allSettled(
      mock.items.map((item) => pending.current.get(item.id)),
    );
    return results.flatMap((r, i) =>
      r.status === "rejected" || all[mock.items[i].id].ink ? [i + 1] : [],
    );
  }
  const answered = (key: string) => !!all[key].keep.length || hasAnswer(all[key].draft);
  return {
    all,
    answered,
    edit,
    settle,
    draftKey,
    ink: (key: string, ink: boolean) => patch(key, { ink }),
  };
}
