import type { Item } from "./types";
import { id, study } from "./api";
import { hasApiCode } from "../shared/apiRequest";
import { useRead, zone } from "./query";
import { Loading, useCopy } from "./ui";
import { Stem, Text } from "./AnswerEditor";

export default function WorkedExample({
  cid,
  itemId,
  start,
  disabled,
}: {
  cid: string;
  itemId: string;
  start?: () => void;
  disabled?: boolean;
}) {
  const c = useCopy();
  const example = useRead<{ item: Item; worked_solution_markdown: string }>(
    study(cid) + "/worked-examples/" + id(itemId) + "?" + new URLSearchParams({ timezone: zone() }),
  );
  const missing = hasApiCode(example.error, 404, "no_worked_example");
  if (!missing && (!example.data || example.error)) return <Loading query={example} />;
  return (
    <section className="line">
      <h3>{c("Worked example", "Lösungsbeispiel")}</h3>
      {missing ? (
        <p role="status">
          {c("No worked example is available.", "Kein Lösungsbeispiel verfügbar.")}
        </p>
      ) : (
        example.data && (
          <>
            <Stem item={example.data.item} />
            <Text text={example.data.worked_solution_markdown} />
          </>
        )
      )}
      {start && (
        <button disabled={disabled} onClick={start}>
          {c("Try the next problem", "Nächste Aufgabe versuchen")}
        </button>
      )}
    </section>
  );
}
