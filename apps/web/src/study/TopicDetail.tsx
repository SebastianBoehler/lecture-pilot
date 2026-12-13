import { useI18n } from "../i18n/i18n";
import type { Area } from "./areas";
import { AreaEditor } from "./AreaEditor";
import { useState } from "react";
import { IssueProblem } from "./IssueProblem";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { id, knowledge, study, write } from "./api";
import { useIssue, useRead } from "./query";
import { useCopy, Loading, Problem } from "./ui";
import { Text } from "./AnswerEditor";
import type { Bank, Concept } from "./types";
import type { Go } from "../shell/appRoute";
type Props = { cid: string; go: Go };
export function ConceptEditor({
  cid,
  current,
  areas,
  concepts,
  select,
}: {
  cid: string;
  current: Concept;
  areas: Area[];
  concepts: Concept[];
  select: (id: string) => void;
}) {
  const c = useCopy();
  const { t } = useI18n();
  const area = areas.find((x) => x.id === current.area_id);
  const [title, setTitle] = useState(current.title);
  const [target, setTarget] = useState("");
  const base = knowledge(cid) + "/concepts";
  const client = useQueryClient();
  const edit = useMutation({
    mutationFn: (
      patch:
        | { area_id: string }
        | { title: string }
        | { not_examined: boolean }
        | { into: string; from: string[] },
    ) =>
      "into" in patch
        ? write<Concept>(base + "/merge", patch)
        : write<Concept>(base + "/" + id(current.id), patch, "PATCH"),
    onSuccess: async (result) => {
      await client.invalidateQueries({
        predicate: ({ queryKey: [path] }) =>
          typeof path === "string" &&
          (path === base ||
            path === knowledge(cid) + "/areas" ||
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
      {!!areas.length && (
        <label>
          {t("study.move")}{" "}
          <select value={area?.id ?? ""} onChange={(e) => edit.mutate({ area_id: e.target.value })}>
            {!area && (
              <option disabled value="">
                —
              </option>
            )}
            {areas.map((a) => (
              <option key={a.id} value={a.id}>
                {a.title}
              </option>
            ))}
          </select>
        </label>
      )}
      {area && <AreaEditor key={area.id + area.title} cid={cid} area={area} />}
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
export function Items({ cid, conceptId, go }: Props & { conceptId: string }) {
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
  const held = query.data.items.filter((x) => x.reserved);
  const available = query.data.items.filter((x) => !x.reserved);
  const render = (
    { item, status, reserved, evidence_state }: Bank["items"][number],
    index: number,
  ) => (
    <div className="line" key={item.id}>
      {!reserved && evidence_state && evidence_state !== "untested" && <Text text={item.stem} />}
      {reserved && held.length === 1 && (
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
          {c("Practice", "Üben")} · {index + 1} · {item.est_minutes} min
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
  );
  return (
    <>
      <IssueProblem error={issue.error} cid={cid} go={go} />
      <Problem error={flag.error} />
      {available.map(render)}
      {held.length === 1
        ? held.map(render)
        : held.length > 1 && (
            <details>
              <summary>
                {c("Reserved for a delayed check", "Für einen späteren Test reserviert")} (
                {held.length})
              </summary>
              <p>
                {c(
                  "Practising a question now uses it up.",
                  "Beim Üben wird die jeweilige Aufgabe verbraucht.",
                )}
              </p>
              {held.map(render)}
            </details>
          )}
    </>
  );
}
