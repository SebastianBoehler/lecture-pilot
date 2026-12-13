import { useMutation, useQueryClient } from "@tanstack/react-query";
import { knowledge, study, write } from "./api";
import type { Area } from "./areas";
import type { Concept, Relevance } from "./types";
import { useCopy } from "./ui";

const LEVELS: Relevance[] = ["core", "normal", "unlikely", "skip"];
const relevanceOf = (x: Concept): Relevance => x.owner_flags.relevance ?? "normal";

/** The learner's call on how likely topics are examined: core topics come first and the plan
 * secures them to pass before the rest; skipped topics get no new work. */
export function RelevancePicker({
  cid,
  conceptIds,
  value,
  label,
}: {
  cid: string;
  conceptIds: string[];
  value: Relevance | null; // null: the topics differ
  label: string;
}) {
  const c = useCopy();
  const client = useQueryClient();
  const names: Record<Relevance, string> = {
    core: c("Core", "Kern"),
    normal: c("Normal", "Normal"),
    unlikely: c("Unlikely", "Unwahrscheinlich"),
    skip: c("Skip", "Weglassen"),
  };
  const set = useMutation({
    mutationFn: (relevance: Relevance) =>
      write(study(cid) + "/overrides", {
        kind: "set_relevance",
        concept_ids: conceptIds,
        relevance,
      }),
    onSuccess: () =>
      client.invalidateQueries({
        predicate: ({ queryKey: [path] }) =>
          typeof path === "string" &&
          (path.startsWith(knowledge(cid)) ||
            path === study(cid) + "/progress" ||
            path.startsWith("/study/today")),
      }),
  });
  return (
    <fieldset className="relevance" disabled={set.isPending || !conceptIds.length}>
      <legend>{label}</legend>
      <div className="relevance-options">
        {LEVELS.map((level) => (
          <button key={level} aria-pressed={value === level} onClick={() => set.mutate(level)}>
            {names[level]}
          </button>
        ))}
      </div>
      {set.isError && (
        <p className="form-error" role="alert">
          {c("This did not save. Try again.", "Das wurde nicht gespeichert. Versuch es erneut.")}
        </p>
      )}
    </fieldset>
  );
}

export function AreaRelevance({
  cid,
  area,
  concepts,
}: {
  cid: string;
  area?: Area;
  concepts: Concept[];
}) {
  const c = useCopy();
  if (!area) return null;
  const members = concepts.filter((x) => x.area_id === area.id);
  const values = new Set(members.map(relevanceOf));
  return (
    <div className="area-relevance">
      <RelevancePicker
        cid={cid}
        conceptIds={members.map((x) => x.id)}
        value={values.size === 1 ? [...values][0] : null}
        label={c(
          "How likely is this area in the exam?",
          "Wie wahrscheinlich kommt dieser Bereich dran?",
        )}
      />
      <small>
        {c(
          "Core areas come first: the plan secures enough to pass before it fills in the rest.",
          "Kernbereiche zuerst: Der Plan sichert genug zum Bestehen, bevor der Rest drankommt.",
        )}
      </small>
    </div>
  );
}

export function TopicRelevance({ cid, concept }: { cid: string; concept: Concept }) {
  const c = useCopy();
  return (
    <RelevancePicker
      cid={cid}
      conceptIds={[concept.id]}
      value={relevanceOf(concept)}
      label={c(
        "How likely is this topic in the exam?",
        "Wie wahrscheinlich kommt dieses Thema dran?",
      )}
    />
  );
}
