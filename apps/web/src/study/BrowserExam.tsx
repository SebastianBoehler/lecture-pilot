import { hasInk } from "./drafts";
import { Confidence } from "./Confidence";
import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useVersionUpdateActivity } from "../shell/VersionUpdateBoundary";
import { apiRequest } from "../shared/apiRequest";
import { apiUrl } from "../shared/api";
import { id, multipart, write } from "./api";
import { Problem, useCopy } from "./ui";
import { AnswerEditor, emptyDraft, Stem } from "./AnswerEditor";
import { ExamTimer, useSeconds, deadlineReached } from "./ExamTimer";
import type { Draft, Mock, Answer } from "./attemptTypes";
import type { Item } from "./types";

function answerPath(path: string, itemId: string) {
  return path + "/answers/" + id(itemId);
}
export function BrowserExam({
  path,
  mock,
  report,
  waitForSubmission,
}: {
  path: string;
  mock: Mock;
  report: (questions: number[]) => void;
  waitForSubmission: () => void;
}) {
  const c = useCopy();
  const client = useQueryClient();
  const [saving, setSaving] = useState<Record<string, Promise<void>>>({});
  const [ink, setInk] = useState<Record<string, boolean>>(() =>
    Object.fromEntries(
      mock.items.map((item) => [item.id, hasInk("study:" + answerPath(path, item.id))]),
    ),
  );
  const [reviewing, review] = useState(false);
  const dirty = Object.values(ink).some(Boolean);
  const [ratings, setRatings] = useState<Record<string, number>>({});
  const left = useSeconds(mock);
  const expired = left === 0;
  const tried = useRef(false);
  const send = useMutation({
    mutationFn: async (automatic: boolean) => {
      const tasks = mock.items.map((item) => saving[item.id]);
      const settled = await Promise.allSettled(tasks);
      report(
        settled.flatMap((result, i) =>
          result.status === "rejected" || ink[mock.items[i].id] ? [i + 1] : [],
        ),
      );
      if (automatic) {
        const current = await apiRequest<Mock>(path, "HTTP");
        if (current.submitted_at || !deadlineReached(current)) return current;
      }
      return write<Mock>(path + "/submit", { confidence: ratings });
    },
    onError: () => {
      if (expired) waitForSubmission();
      else review(false);
    },
    onSuccess: (m) => {
      client.setQueryData([path], m);
      if (!m.submitted_at && deadlineReached(m)) waitForSubmission();
    },
  });
  useVersionUpdateActivity(true);
  const { mutate, isPending } = send;
  useEffect(() => {
    if (!expired) tried.current = false;
    else if (!tried.current && !isPending) {
      tried.current = true;
      mutate(true);
    }
  }, [expired, isPending, mutate]);
  return (
    <section className="study">
      <ExamTimer left={left} />
      {mock.items.map((item, i) => (
        <section className="line" key={item.id}>
          <h3>
            {c("Question", "Aufgabe")} {i + 1}
          </h3>
          <Stem item={item} />
          <MockAnswer
            path={path}
            answer={mock.answers[item.id]}
            item={item}
            locked={expired || isPending || reviewing}
            onInk={(value) => setInk((prev) => ({ ...prev, [item.id]: value }))}
            track={(p) => setSaving((s) => ({ ...s, [item.id]: p }))}
          />
        </section>
      ))}
      {dirty && (
        <p role="alert">
          {c(
            "Attach or clear your handwriting. Only attached pages are saved.",
            "Hänge deine Handschrift an oder lösche sie. Nur angehängte Seiten werden gespeichert.",
          )}
        </p>
      )}
      {reviewing && !expired ? (
        <>
          <button disabled={isPending} onClick={() => review(false)}>
            {c("Back to answers", "Zurück zu den Antworten")}
          </button>
          <Confidence
            ids={mock.items.map((item) => item.id)}
            disabled={isPending}
            ratings={ratings}
            setRatings={setRatings}
            submit={() => {
              if (
                window.confirm(
                  c(
                    "Submit exam? You can no longer change your answers after submitting.",
                    "Klausur abgeben? Danach kannst du deine Antworten nicht mehr ändern.",
                  ),
                )
              )
                mutate(false);
            }}
          />
        </>
      ) : (
        <button
          className="primary-button"
          disabled={isPending || dirty || expired}
          onClick={() => review(true)}
        >
          {c("Review & finish", "Prüfen und abschließen")}
        </button>
      )}
      <Problem error={send.error} />
    </section>
  );
}

function MockAnswer({
  answer,
  item,
  path,
  track,
  locked,
  onInk,
}: {
  answer?: Answer;
  item: Item;
  path: string;
  track: (p: Promise<void>) => void;
  locked: boolean;
  onInk: (value: boolean) => void;
}) {
  const c = useCopy();
  const [draft, setDraft] = useState<Draft>(() => ({ ...emptyDraft(), ...answer, images: [] }));
  const [keep, setKeep] = useState(answer?.images ?? []);
  const revision = useRef(0);
  const uploaded = useRef(new WeakMap<File, string>());
  const save = useMutation({
    scope: { id: path + "/" + item.id },
    mutationFn: async ({
      next,
      retain,
      version,
    }: {
      next: Draft;
      retain: string[];
      version: number;
    }) => {
      if (version !== revision.current) return;
      if (next.markdown !== undefined || next.numeric !== undefined) {
        await new Promise((resolve) => setTimeout(resolve, 250));
        if (version !== revision.current) return;
      }
      const refs = [...retain];
      const images: File[] = [];
      for (const file of next.images) {
        const ref = uploaded.current.get(file);
        if (ref) refs.push(ref);
        else images.push(file);
      }
      const form = multipart({ ...next, images }, crypto.randomUUID());
      form.set("keep_images", JSON.stringify(refs));
      const saved = await write<Answer>(answerPath(path, item.id), form, "PUT");
      if (images.length) {
        if (saved?.images.length !== refs.length + images.length)
          throw Error(c("Missing saved photo references.", "Gespeicherte Fotoreferenzen fehlen."));
        images.forEach((file, i) => uploaded.current.set(file, saved.images[refs.length + i]));
      }
    },
  });
  function edit(next: Draft, retain = keep) {
    setDraft(next);
    const p = save.mutateAsync({ next, retain, version: ++revision.current });
    void p.catch(() => {});
    track(p);
  }
  return (
    <>
      <fieldset disabled={locked}>
        {keep.map((url) => (
          <div key={url} className="row">
            <img
              className="answer-photo"
              src={apiUrl(url)}
              alt={c("Saved page", "Gespeicherte Seite")}
            />
            <button
              onClick={() => {
                const refs = keep.filter((x) => x !== url);
                setKeep(refs);
                edit(draft, refs);
              }}
            >
              {c("Remove saved photo", "Gespeichertes Foto entfernen")}
            </button>
          </div>
        ))}
        <AnswerEditor
          draftKey={"study:" + answerPath(path, item.id)}
          item={item}
          draft={draft}
          onChange={edit}
          onInk={onInk}
        />
      </fieldset>
      {save.isPending ? (
        <small role="status">{c("Saving…", "Speichert…")}</small>
      ) : (
        save.isSuccess && <small>{c("Saved", "Gespeichert")}</small>
      )}
      <Problem error={save.error} retry={() => edit(draft)} />
    </>
  );
}
