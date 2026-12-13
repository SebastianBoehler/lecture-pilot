import { useEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useVersionUpdateActivity } from "../shell/VersionUpdateBoundary";
import { apiUrl } from "../shared/api";
import { useJob, useRead } from "./query";
import { id, multipart, study, knowledge, write } from "./api";
import { Loading, Problem, useCopy } from "./ui";
import { AnswerEditor, emptyDraft, Stem } from "./AnswerEditor";
import { GradeSummary, Submitted } from "./Feedback";
import type { Draft, Mock, Attempt } from "./attemptTypes";
import type { Graph, Item } from "./types";
import type { Go } from "../shell/appRoute";

type Props = { cid: string; mid?: string; go: Go };
export default function Exam({ cid, mid, go }: Props) {
  const c = useCopy();
  const base = study(cid) + "/mocks";
  const [minutes, setMinutes] = useState("");
  const start = useMutation({
    mutationFn: (kind: Mock["kind"]) =>
      write<Mock>(base, { kind, minutes: minutes ? Number(minutes) : undefined }),
    onSuccess: (m) => go({ view: "mock", courseId: cid, mockId: m.mock_id }),
  });
  if (mid) return <Paper cid={cid} path={base + "/" + id(mid)} go={go} />;
  return (
    <section className="study">
      <h2>{c("Timed exam", "Prüfung mit Zeitlimit")}</h2>
      <p>
        {c(
          "The timer starts immediately. Answers are saved automatically. Feedback follows submission.",
          "Die Zeit läuft ab dem Start. Antworten werden automatisch gespeichert. Feedback folgt nach Abgabe.",
        )}
      </p>
      <label>
        {c("Minutes (optional)", "Minuten (optional)")}{" "}
        <input type="number" min={1} value={minutes} onChange={(e) => setMinutes(e.target.value)} />
      </label>
      <fieldset
        className="row"
        disabled={
          start.isPending ||
          (!!minutes && (!Number.isInteger(Number(minutes)) || Number(minutes) < 1))
        }
      >
        <button className="primary-button" onClick={() => start.mutate("mock")}>
          {c("Start timed mock", "Probeklausur starten")}
        </button>
        <button
          onClick={() => {
            if (
              window.confirm(
                c(
                  "Open the reserved paper and start the timer?",
                  "Reservierte Klausur öffnen und Zeit starten?",
                ),
              )
            )
              start.mutate("sealed");
          }}
        >
          {c("Start sealed paper", "Versiegelte Klausur starten")}
        </button>
      </fieldset>
      <Problem error={start.error} />
    </section>
  );
}
function submitted(m: Mock) {
  return !!m.submitted_at || !!m.results?.length;
}
function Paper({ cid, path, go }: { cid: string; path: string; go: Go }) {
  const c = useCopy();
  const client = useQueryClient();
  const query = useJob<Mock>(
    path,
    (m) =>
      submitted(m) &&
      (!m.results?.length || m.results.some((x) => !x.grade || x.grade.status === "pending")),
  );
  const [saving, setSaving] = useState<Record<string, Promise<void>>>({});
  const send = useMutation({
    mutationFn: async () => {
      await Promise.all(Object.values(saving));
      return write<Mock>(path + "/submit");
    },
    onSuccess: (m) => {
      client.setQueryData([path], m);
    },
  });
  const [now, tick] = useState(() => Date.now());
  const m = query.data;
  const done = m && submitted(m);
  const left = m ? Math.max(0, Math.ceil((Date.parse(m.ends_at) - now) / 1000)) : null;
  const expired = left === 0;
  const tried = useRef(false);
  useVersionUpdateActivity(!done);
  useEffect(() => {
    if (done || expired) return;
    const timer = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [done, expired]);
  const { mutate, isPending } = send;
  useEffect(() => {
    if (!done && expired && !tried.current && !isPending) {
      tried.current = true;
      mutate();
    }
  }, [done, expired, isPending, mutate]);
  if (!m || left === null) return <Loading query={query} />;
  if (done)
    return (
      <section className="study">
        <Problem error={query.error} retry={query.refetch} />
        <Results cid={cid} results={m.results ?? []} go={go} />
      </section>
    );
  return (
    <section className="study">
      <strong className="timer" role="timer">
        {c("Remaining", "Verbleibend")} · {Math.floor(left / 60)}:
        {String(left % 60).padStart(2, "0")}
      </strong>
      {m.items.map((item, i) => (
        <section className="line" key={item.id}>
          <h3>
            {c("Question", "Aufgabe")} {i + 1}
          </h3>
          <Stem item={item} />
          <MockAnswer
            path={path}
            mock={m}
            item={item}
            locked={expired || isPending}
            track={(promise) => setSaving((s) => ({ ...s, [item.id]: promise }))}
          />
        </section>
      ))}
      <button className="primary-button" disabled={isPending} onClick={() => mutate()}>
        {c("Submit exam", "Klausur abgeben")}
      </button>
      <Problem error={send.error} />
    </section>
  );
}

function MockAnswer({
  mock,
  item,
  path,
  track,
  locked,
}: {
  mock: Mock;
  item: Item;
  path: string;
  track: (p: Promise<void>) => void;
  locked: boolean;
}) {
  const c = useCopy();
  const answer = mock.answers[item.id];
  const [draft, setDraft] = useState<Draft>(() => ({ ...emptyDraft(item), ...answer, images: [] }));
  const [keep, setKeep] = useState(!!answer?.images.length);
  const original = answer?.images ?? [];
  // Serialize writes per question and coalesce typing bursts before uploading images again.
  const revision = useRef(0);
  const save = useMutation({
    scope: { id: path + "/" + item.id },
    mutationFn: async ({
      next,
      retain,
      version,
    }: {
      next: Draft;
      retain: boolean;
      version: number;
    }) => {
      if (version !== revision.current) return;
      if (next.markdown !== undefined || next.numeric !== undefined) {
        await new Promise((resolve) => setTimeout(resolve, 250));
        if (version !== revision.current) return;
      }
      const images = retain
        ? await Promise.all(
            original.map(async (url, i) => {
              const r = await fetch(apiUrl(url));
              if (!r.ok)
                throw Error(c("Cannot load saved photo.", "Gespeichertes Foto nicht verfügbar."));
              const blob = await r.blob();
              return new File([blob], "page" + i + (blob.type === "image/png" ? ".png" : ".jpg"), {
                type: blob.type,
              });
            }),
          )
        : [];
      await write(
        path + "/answers/" + id(item.id),
        multipart({ ...next, images: [...images, ...next.images] }, crypto.randomUUID()),
        "PUT",
      );
    },
  });
  function edit(next: Draft, retain = keep) {
    setDraft(next);
    const p = save.mutateAsync({ next, retain, version: ++revision.current });
    void p.catch(() => {}); // Both the inline error and the submission barrier observe this failure.
    track(p);
  }
  return (
    <>
      <fieldset disabled={locked}>
        {keep && (
          <>
            <Submitted answer={answer} item={item} />
            <button
              onClick={() => {
                setKeep(false);
                edit(draft, false);
              }}
            >
              {c("Remove saved photos", "Gespeicherte Fotos entfernen")}
            </button>
          </>
        )}
        <AnswerEditor item={item} draft={draft} onChange={edit} />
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

function Results({ cid, go, results }: { cid: string; go: Go; results: Attempt[] }) {
  const c = useCopy();
  const graph = useRead<Graph>(knowledge(cid) + "/concepts");
  const byConcept = new Map<string, Attempt[]>();
  for (const a of results)
    for (const key of a.item.concept_ids) byConcept.set(key, [...(byConcept.get(key) ?? []), a]);
  return (
    <>
      <h2>{c("Exam results", "Prüfungsergebnis")}</h2>
      {(!results.length || results.some((a) => !a.grade || a.grade.status === "pending")) && (
        <p role="status">{c("Grading…", "Bewertung läuft…")}</p>
      )}
      <Problem error={graph.error} />
      {Array.from(byConcept, ([key, attempts]) => {
        const graded = attempts
          .map((a) => a.grade)
          .filter((g) => g?.status === "done" && !g.disputed && !g.uncertain);
        return (
          <p key={key}>
            <strong>{graph.data?.concepts.find((x) => x.id === key)?.title ?? key}</strong> ·{" "}
            {graded.reduce((n, g) => n + g!.score, 0)}/
            {graded.reduce((n, g) => n + g!.max_score, 0)} ·{" "}
            {attempts
              .map((a) => a.grade?.named_error)
              .filter(Boolean)
              .join(", ")}
          </p>
        );
      })}
      {results.map((a, i) => (
        <section className="line" key={a.attempt_id}>
          <h3>
            {c("Question", "Aufgabe")} {i + 1}
          </h3>
          <Stem item={a.item} />
          {a.grade?.status === "done" && <GradeSummary grade={a.grade} />}
          {a.grade?.status === "failed" && <p role="alert">{a.grade.error}</p>}
          <button onClick={() => go({ view: "attempt", courseId: cid, attemptId: a.attempt_id })}>
            {c("Review answer", "Antwort prüfen")}
          </button>
        </section>
      ))}
    </>
  );
}
