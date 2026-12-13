import { lazy, Suspense, useState, useRef } from "react";
import { ConceptEditor, Items } from "./TopicDetail";
import { ApiRequestError } from "../shared/apiRequest";
import { knowledge } from "./api";
import { useRead } from "./query";
import { useCopy, percent, Loading } from "./ui";
import { Text } from "./AnswerEditor";
import type { Graph } from "./types";
import type { Go } from "../shell/appRoute";
const ConceptGraph = lazy(() => import("./ConceptGraph"));
type Props = { cid: string; go: Go };
export default function Concepts({ cid, go, lessons }: Props & { lessons: boolean }) {
  const c = useCopy();
  const searchBox = useRef<HTMLInputElement>(null);
  const detail = useRef<HTMLHeadingElement>(null);
  const [search, filter] = useState("");
  const [limit, extend] = useState(10);
  const [selected, select] = useState("");
  const [graph, showGraph] = useState(false);
  const query = useRead<Graph>(knowledge(cid) + "/concepts");
  if (
    (query.error instanceof ApiRequestError && query.error.status === 409) ||
    query.data?.concepts.length === 0
  )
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
  const requires = edges.filter((e) => e.kind === "prerequisite");
  const dependent = new Set(requires.map((e) => e.to));
  const groups = lessons
    ? ([
        [c("Ready to read", "Zum Lesen bereit"), concepts.filter((x) => x.has_lesson)],
        [c("Create a lesson", "Lektion erstellen"), concepts.filter((x) => !x.has_lesson)],
      ] as const)
    : ([
        [
          c("Start here", "Hier beginnen"),
          concepts.filter((x) => !dependent.has(x.id) && !x.owner_flags.not_examined),
        ],
        [
          c("Build on the basics", "Aufbauende Themen"),
          concepts.filter((x) => dependent.has(x.id) && !x.owner_flags.not_examined),
        ],
        [
          c("Not examined", "Nicht prüfungsrelevant"),
          concepts.filter((x) => x.owner_flags.not_examined),
        ],
      ] as const);
  const matches = groups.flatMap(([label, rows]) =>
    rows
      .filter((x) => x.title.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()))
      .map((x) => ({ label, x })),
  );
  const current = concepts.find((x) => x.id === selected) ?? matches[0]?.x;
  function choose(key: string) {
    select(key);
    if (!matches.some(({ x }) => x.id === key)) filter("");
    requestAnimationFrame(() => detail.current?.focus());
  }
  const links = edges.filter((e) => e.to === current?.id || e.from === current?.id);
  const connected = new Set(links.flatMap((e) => [e.from, e.to]));
  return (
    <div className={"study topic-workspace" + (selected ? " chosen" : "")}>
      <div className="topic-index study">
        <div className="row">
          <h2>{lessons ? c("Lessons", "Lektionen") : c("Topics", "Themen")}</h2>
          <button
            onClick={() => go({ view: "course", courseId: cid, tab: lessons ? "map" : "lessons" })}
          >
            {lessons ? c("All topics", "Alle Themen") : c("Lessons", "Lektionen")}
          </button>
        </div>
        <input
          ref={searchBox}
          type="search"
          aria-label={c("Search topics", "Themen suchen")}
          placeholder={c("Search topics", "Themen suchen") + " (" + concepts.length + ")"}
          value={search}
          onChange={(e) => {
            filter(e.target.value);
            select("");
            extend(10);
            showGraph(false);
          }}
        />
        <div className="topic-list">
          {matches.slice(0, limit).map(({ x, label }, i) => (
            <div key={x.id}>
              {label !== matches[i - 1]?.label && <h3>{label}</h3>}
              <button aria-pressed={x === current} onClick={() => choose(x.id)}>
                <span>{x.title}</span>
                <small>{x.owner_flags.not_examined ? "" : percent(x.exam_weight)}</small>
              </button>
            </div>
          ))}
        </div>
        {matches.length > limit && (
          <button onClick={() => extend(limit + 10)}>
            {c("Show more", "Mehr anzeigen")} · {limit} / {matches.length}
          </button>
        )}
        {!matches.length && (
          <p role="status">{c("No matching topics.", "Keine passenden Themen.")}</p>
        )}
      </div>
      {current && (
        <section className="topic-detail" key={current.id}>
          <button
            className="secondary-button topic-back"
            onClick={() => {
              select("");
              requestAnimationFrame(() => searchBox.current?.focus());
            }}
          >
            {c("All topics", "Alle Themen")}
          </button>
          <h2 ref={detail} tabIndex={-1}>
            {current.title}
          </h2>
          <small>
            {labels[current.evidence_state]} ·{" "}
            {current.owner_flags.not_examined
              ? c("Not examined", "Nicht prüfungsrelevant")
              : c("Exam weight", "Prüfungsgewicht") + " " + percent(current.exam_weight)}
          </small>
          <Text text={current.summary} />
          <div className="row">
            <button className="primary-button" onClick={() => lesson(current.id)}>
              {current.has_lesson
                ? c("Open lesson", "Lektion öffnen")
                : c("Create lesson", "Lektion erstellen")}
            </button>
            {links.length > 0 && (
              <button aria-expanded={graph} onClick={() => showGraph(!graph)}>
                {c("Prerequisite graph", "Voraussetzungsgraph")}
              </button>
            )}
          </div>
          {requires
            .filter((e) => e.to === current.id)
            .map((e) => (
              <button key={e.from} onClick={() => choose(e.from)}>
                {c("Requires", "Voraussetzung")} · {concepts.find((x) => x.id === e.from)?.title}
              </button>
            ))}
          {graph && links.length > 0 && (
            <Suspense fallback={<p role="status">{c("Loading graph…", "Karte wird geladen…")}</p>}>
              <ConceptGraph
                graph={{ edges: links, concepts: concepts.filter((x) => connected.has(x.id)) }}
                labels={labels}
                select={choose}
              />
            </Suspense>
          )}
          <details>
            <summary>{c("Edit topic", "Thema bearbeiten")}</summary>
            <ConceptEditor
              key={current.title}
              cid={cid}
              current={current}
              concepts={concepts}
              select={choose}
            />
          </details>
          {!lessons && (
            <>
              <h3 className="line">
                {c("Extra practice", "Zusätzlich üben")} ({current.item_count})
              </h3>
              <small>
                {current.counts.attempts} {c("attempts", "Versuche")} ·{" "}
                {current.counts.unaided_passes} {c("unaided passes", "selbstständig bestanden")}
              </small>
              <Items cid={cid} go={go} conceptId={current.id} />
            </>
          )}
        </section>
      )}
    </div>
  );
}
