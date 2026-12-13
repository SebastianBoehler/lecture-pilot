import { lazy, Suspense, useState } from "react";
import { IssueProblem } from "./IssueProblem";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ApiRequestError } from "../shared/apiRequest";
import { id, knowledge, study, write } from "./api";
import { useIssue, useRead } from "./query";
import { useCopy, percent, Loading, Problem } from "./ui";
import { Text } from "./AnswerEditor";
import type { Bank, Concept, Graph } from "./types";
import type { Go } from "../shell/appRoute";
const ConceptGraph = lazy(() => import("./ConceptGraph"));
type Props = { cid: string; go: Go };
export default function Concepts({ cid, go, lessons }: Props & { lessons: boolean }) {
  const c = useCopy();
  const [selected, select] = useState("");
  const [graph, showGraph] = useState(false);
  const query = useRead<Graph>(knowledge(cid) + "/concepts");
  if (query.error instanceof ApiRequestError && query.error.status === 409)
    return (
      <div className="study">
        <p>
          {c(
            "Prepare your materials to see the topics in this course.",
            "Bereite deine Materialien vor, um die Kursthemen zu sehen.",
          )}
        </p>
        <button className="primary-button" onClick={() => go({ view: "materials", courseId: cid })}>
          {c("Open materials", "Materialien öffnen")}
        </button>
      </div>
    );
  if (!query.data) return <Loading query={query} />;
  const { concepts, edges } = query.data;
  const current = concepts.find((x) => x.id === selected);
  const labels = {
    untested: c("Untested", "Ungeprüft"),
    needs_work: c("Needs work", "Übung nötig"),
    supported: c("With help", "Mit Hilfe"),
    independent_once: c("Independent once", "Einmal selbstständig"),
    demonstrated_after_delay: c("Demonstrated after delay", "Mit Abstand nachgewiesen"),
    relearning: c("Relearning", "Erneut lernen"),
  };
  function lesson(conceptId: string) {
    go({ view: "lesson", courseId: cid, conceptId });
  }
  if (!concepts.length)
    return (
      <button className="secondary-button" onClick={() => go({ view: "materials", courseId: cid })}>
        {c("Process materials to build the map", "Materialien für die Karte verarbeiten")}
      </button>
    );
  return (
    <section className="study">
      {lessons && (
        <button onClick={() => go({ view: "course", courseId: cid, tab: "map" })}>
          {c("All topics", "Alle Themen")}
        </button>
      )}
      {!lessons && (
        <div className="row">
          <button aria-pressed={!graph} onClick={() => showGraph(false)}>
            {c("List", "Liste")}
          </button>
          <button aria-pressed={graph} onClick={() => showGraph(true)}>
            {c("Prerequisite graph", "Voraussetzungsgraph")}
          </button>
          <button onClick={() => go({ view: "course", courseId: cid, tab: "lessons" })}>
            {c("Lessons", "Lektionen")}
          </button>
          <small>
            {c("Weight in exam · observed evidence", "Prüfungsgewicht · beobachtete Leistung")}
          </small>
        </div>
      )}
      {graph ? (
        <Suspense fallback={<p role="status">{c("Loading graph…", "Karte wird geladen…")}</p>}>
          <ConceptGraph graph={query.data} labels={labels} select={select} />
        </Suspense>
      ) : (
        concepts.map((x) => (
          <button
            key={x.id}
            className={"concept " + x.evidence_state}
            aria-pressed={x === current}
            onClick={() => (lessons ? lesson(x.id) : select(x.id))}
          >
            <strong>{x.title}</strong>
            <small>
              {lessons
                ? x.has_lesson
                  ? c("Open", "Öffnen")
                  : c("Generate", "Erstellen")
                : (x.owner_flags.not_examined
                    ? c("Not examined", "Nicht prüfungsrelevant")
                    : percent(x.exam_weight)) +
                  " · " +
                  labels[x.evidence_state]}
            </small>
          </button>
        ))
      )}
      {current && (
        <section className="line">
          <h2>{current.title}</h2>
          <Text text={current.summary} />
          <p>
            {current.counts.attempts} {c("attempts", "Versuche")} · {current.counts.unaided_passes}{" "}
            {c("unaided passes", "selbstständig bestanden")} · {current.item_count}{" "}
            {c("items", "Aufgaben")}
          </p>
          {edges
            .filter((e) => e.to === selected && e.kind === "prerequisite")
            .map((e) => (
              <button key={e.from} onClick={() => select(e.from)}>
                {c("Requires", "Voraussetzung")} · {concepts.find((x) => x.id === e.from)?.title}
              </button>
            ))}
          <button onClick={() => lesson(selected)}>{c("Open lesson", "Lektion öffnen")}</button>
          <ConceptEditor
            key={current.id + current.title}
            cid={cid}
            current={current}
            concepts={concepts}
            select={select}
          />
          <Items key={current.id} cid={cid} go={go} conceptId={current.id} />
        </section>
      )}
    </section>
  );
}

function ConceptEditor({
  cid,
  current,
  concepts,
  select,
}: {
  cid: string;
  current: Concept;
  concepts: Concept[];
  select: (id: string) => void;
}) {
  const c = useCopy();
  const [title, setTitle] = useState(current.title);
  const [target, setTarget] = useState("");
  const base = knowledge(cid) + "/concepts";
  const client = useQueryClient();
  const edit = useMutation({
    mutationFn: (
      patch: { title: string } | { not_examined: boolean } | { into: string; from: string[] },
    ) =>
      "into" in patch
        ? write<Concept>(base + "/merge", patch)
        : write<Concept>(base + "/" + id(current.id), patch, "PATCH"),
    onSuccess: async (result) => {
      await client.invalidateQueries({
        predicate: ({ queryKey: [path] }) =>
          typeof path === "string" &&
          (path === base ||
            path.startsWith(knowledge(cid) + "/items?") ||
            path === study(cid) + "/progress" ||
            path.startsWith("/study/today?")),
      });
      select(result.id);
    },
  });
  return (
    <fieldset disabled={edit.isPending}>
      <div className="row">
        <input
          aria-label={c("Concept name", "Konzeptname")}
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
        <button
          disabled={!title.trim() || title === current.title}
          onClick={() => edit.mutate({ title: title.trim() })}
        >
          {c("Rename", "Umbenennen")}
        </button>
        <label>
          <input
            type="checkbox"
            checked={!!current.owner_flags.not_examined}
            onChange={(e) => edit.mutate({ not_examined: e.target.checked })}
          />
          {c("Not examined", "Nicht prüfungsrelevant")}
        </label>
      </div>
      <div className="row">
        <select
          value={target}
          aria-label={c("Merge into", "Zusammenführen mit")}
          onChange={(e) => setTarget(e.target.value)}
        >
          <option value="">{c("Merge into…", "Zusammenführen mit…")}</option>
          {concepts
            .filter((x) => x !== current)
            .map((x) => (
              <option value={x.id} key={x.id}>
                {x.title}
              </option>
            ))}
        </select>
        <button
          disabled={!target}
          onClick={() => {
            if (
              window.confirm(
                c("Merge these concepts permanently?", "Diese Konzepte dauerhaft zusammenführen?"),
              )
            )
              edit.mutate({ into: target, from: [current.id] });
          }}
        >
          {c("Merge", "Zusammenführen")}
        </button>
      </div>
      <Problem error={edit.error} />
    </fieldset>
  );
}
function Items({ cid, conceptId, go }: Props & { conceptId: string }) {
  const c = useCopy();
  const base = knowledge(cid) + "/items";
  const query = useRead<Bank>(base + "?concept_id=" + id(conceptId));
  const issue = useIssue(cid, go);
  const flag = useMutation({
    mutationFn: ({ item, reason }: { item: string; reason: string }) =>
      write(base + "/" + id(item) + "/flag", { reason }),
    onSuccess: () => query.refetch(),
  });
  if (!query.data) return <Loading query={query} />;
  return (
    <>
      <IssueProblem error={issue.error} cid={cid} go={go} />
      <Problem error={flag.error} />
      {query.data.items.map(({ item, status, reserved, evidence_state }) => (
        <div className="line" key={item.id}>
          {!reserved && evidence_state && evidence_state !== "untested" && (
            <Text text={item.stem} />
          )}
          {reserved && (
            <small>
              {c(
                "Reserved for a delayed check. Practising now uses this item.",
                "Für einen späteren Test reserviert. Beim Üben wird diese Aufgabe verbraucht.",
              )}
            </small>
          )}
          <div className="row">
            <button
              disabled={issue.isPending || status !== "active"}
              onClick={() => {
                if (
                  !reserved ||
                  window.confirm(
                    c("Use this reserved item now?", "Reservierte Aufgabe jetzt verbrauchen?"),
                  )
                )
                  issue.mutate({ item_id: item.id, mode: "new" });
              }}
            >
              {c("Practice", "Üben")} · {item.est_minutes} min ·{" "}
              {c("Outside plan", "Außerplanmäßig")}
            </button>
            <button
              disabled={flag.isPending || status !== "active"}
              onClick={() => {
                const reason = window
                  .prompt(
                    c(
                      "Flagging removes evidence for this item. What is wrong?",
                      "Beim Melden entfallen Nachweise für diese Aufgabe. Was stimmt nicht?",
                    ),
                  )
                  ?.trim();
                if (reason) flag.mutate({ item: item.id, reason });
              }}
            >
              {status === "flagged" ? c("Flagged", "Gemeldet") : c("Flag item", "Aufgabe melden")}
            </button>
          </div>
        </div>
      ))}
    </>
  );
}
