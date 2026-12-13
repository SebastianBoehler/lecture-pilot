import { useState } from "react";
import { useRead } from "./query";
import { knowledge } from "./api";
import { Loading, useCopy } from "./ui";
import type { Graph } from "./types";
export function Scope({
  cid,
  concepts,
  setConcepts,
  generated,
  includeGenerated,
}: {
  cid: string;
  concepts: string[];
  setConcepts: (ids: string[]) => void;
  generated: boolean;
  includeGenerated: (v: boolean) => void;
}) {
  const c = useCopy();
  const [open, expand] = useState(false);
  const [search, filter] = useState("");
  const graph = useRead<Graph>(knowledge(cid) + "/concepts", open);
  return (
    <details onToggle={(e) => expand(e.currentTarget.open)}>
      <summary>
        {c("Choose topics", "Themen auswählen")} ({concepts.length || c("all", "alle")})
      </summary>
      <label className="option">
        <input
          type="checkbox"
          checked={generated}
          onChange={(e) => includeGenerated(e.target.checked)}
        />
        {c("Include generated questions", "Generierte Aufgaben einbeziehen")}
      </label>
      <div className="row">
        <input
          type="search"
          value={search}
          onChange={(e) => filter(e.target.value)}
          aria-label={c("Search topics", "Themen suchen")}
          placeholder={c("Search topics", "Themen suchen")}
        />
        {!!concepts.length && (
          <button onClick={() => setConcepts([])}>{c("Reset", "Zurücksetzen")}</button>
        )}
      </div>
      <div className="scope-list">
        {graph.data?.concepts
          .filter(
            (x) =>
              !x.owner_flags.not_examined &&
              x.title.toLocaleLowerCase().includes(search.toLocaleLowerCase()),
          )
          .map((x) => (
            <label className="option" key={x.id}>
              <input
                type="checkbox"
                checked={concepts.includes(x.id)}
                onChange={(e) =>
                  setConcepts(
                    e.target.checked ? [...concepts, x.id] : concepts.filter((k) => k !== x.id),
                  )
                }
              />
              {x.title}
            </label>
          ))}
      </div>
      {open && !graph.data && <Loading query={graph} />}
    </details>
  );
}
