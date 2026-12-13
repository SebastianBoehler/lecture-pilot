import { Text } from "./AnswerEditor";
import { useFacets } from "./evidence";
import type { Grade, Reveal } from "./attemptTypes";
import { useCopy } from "./ui";

export function Verdicts({
  grade,
  reveal,
}: {
  grade: Extract<Grade, { withheld: false }>;
  reveal?: Reveal | null;
}) {
  const c = useCopy();
  const facets = useFacets();
  const outcome = {
    met: c("Met", "Erfüllt"),
    unmet: c("Not met", "Nicht erfüllt"),
    unclear: c("Couldn’t verify", "Nicht überprüfbar"),
    not_elicited: c("Not assessed", "Nicht geprüft"),
  };
  return grade.verdicts.map((v) => {
    const criterion = reveal?.criteria.find((x) => x.id === v.criterion_id);
    return (
      <section className="criterion-result" key={v.criterion_id}>
        <div className="row">
          <strong data-outcome={v.outcome}>{outcome[v.outcome]}</strong>
          {criterion?.facet && <small>{facets[criterion.facet]}</small>}
          {v.region && (
            <small>
              {c("Photo", "Foto")} {v.region.image + 1}
            </small>
          )}
        </div>
        {criterion && <Text text={criterion.text} />}
        {v.quote && <blockquote>{v.quote}</blockquote>}
      </section>
    );
  });
}
