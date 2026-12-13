import { useState } from "react";
import type { Concept, Evidence } from "./types";
import { useEvidence, useFacets } from "./evidence";
import { useCopy } from "./ui";

const WEAK: Evidence[] = ["needs_work", "relearning"];
const weak = (x: Concept) =>
  WEAK.includes(x.evidence_state) || x.facets.some((f) => WEAK.includes(f.state));

export function Mastery({
  concepts,
  onLesson,
}: {
  concepts: Concept[];
  onLesson?: (conceptId: string) => void; // weak topics link to their lesson
}) {
  const c = useCopy();
  const facets = useFacets();
  const evidence = useEvidence();
  const [search, setSearch] = useState("");
  const [limit, extend] = useState(6);
  const attempted = concepts
    .filter((x) => x.counts.attempts || x.facets.length)
    .sort((a, b) => Number(weak(b)) - Number(weak(a))); // what needs work first
  if (!attempted.length) return null;
  const matches = attempted.filter((x) =>
    x.title.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()),
  );
  function status(state: Evidence, n: number) {
    return evidence(state, n) + " · " + n + c(" of 2 later days", " von 2 späteren Tagen");
  }
  return (
    <section className="line">
      <h3>{c("Practice by topic", "Übung nach Thema")}</h3>
      {attempted.length > 6 && (
        <input
          type="search"
          aria-label={c("Find a topic", "Thema suchen")}
          placeholder={c("Find a topic", "Thema suchen")}
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            extend(6);
          }}
        />
      )}
      {!matches.length && <p>{c("No matching topics.", "Keine passenden Themen.")}</p>}
      {matches.slice(0, limit).map((x) => (
        <section key={x.id} className="mastery">
          <div className="topic-status">
            <strong>{x.title}</strong>
            <span>{status(x.evidence_state, x.delayed_passes)}</span>
          </div>
          {!x.facets.length && (
            <p>{c("No skills assessed yet.", "Noch keine Fähigkeiten bewertet.")}</p>
          )}
          {x.facets.map((f) => (
            <div key={f.facet}>
              <strong>{facets[f.facet]}</strong>
              <span>{status(f.state, f.delayed_passes)}</span>
              <small>
                {c("Observations", "Beobachtungen")} · {f.observations}
              </small>
            </div>
          ))}
          {onLesson && weak(x) && (
            <button onClick={() => onLesson(x.id)}>
              {c("Go over the lesson", "Lektion durchgehen")}
            </button>
          )}
        </section>
      ))}
      {limit < matches.length && (
        <button onClick={() => extend(limit + 6)}>
          {c("More topics", "Weitere Themen")} · {limit} / {matches.length}
        </button>
      )}
    </section>
  );
}
