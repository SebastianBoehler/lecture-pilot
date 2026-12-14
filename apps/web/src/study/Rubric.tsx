import { Text } from "./AnswerEditor";
import type { Item } from "./types";
import type { Reveal } from "./attemptTypes";
import { useCopy } from "./ui";

/** `points`: list what a complete answer contains (when no checklist or verdicts show it,
 * e.g. after "I don't know"), so the learner always has something to learn from. */
export function Reference({
  item,
  reveal: r,
  focus,
  points = false,
  marked = false,
}: {
  item: Item;
  reveal: Reveal;
  focus?: boolean;
  points?: boolean;
  /** The self-mark is saved: the checklist is no longer asked for. */
  marked?: boolean;
}) {
  const c = useCopy();
  const empty =
    !r.reference_markdown &&
    !r.worked_solution_markdown &&
    !r.ordering_solution &&
    r.numeric_answer == null &&
    !r.correct_choice_text &&
    !item.choices.length;
  return (
    <>
      <h3 tabIndex={-1} data-stage-focus={focus ? true : undefined}>
        {c("Reference", "Musterlösung")}
      </h3>
      {empty && !points && (
        <p>
          {marked
            ? c(
                "Your materials have no worked solution for this task. The criteria below show what was checked.",
                "Deine Unterlagen enthalten keine Lösung zu dieser Aufgabe. Die Kriterien unten zeigen, was geprüft wurde.",
              )
            : c(
                "Your materials have no worked solution for this task. Mark your answer against the checklist.",
                "Deine Unterlagen enthalten keine Lösung zu dieser Aufgabe. Bewerte deine Antwort anhand der Checkliste.",
              )}
        </p>
      )}
      {points && r.criteria.length > 0 && (
        <>
          <p>
            {empty
              ? c(
                  "Your materials have no worked solution for this task. A complete answer contains:",
                  "Deine Unterlagen enthalten keine Lösung zu dieser Aufgabe. Eine vollständige Antwort enthält:",
                )
              : c("A complete answer contains:", "Eine vollständige Antwort enthält:")}
          </p>
          <ul className="answer-points">
            {r.criteria.map((k) => (
              <li key={k.id}>
                <Text text={k.text} />
              </li>
            ))}
          </ul>
        </>
      )}
      {r.reference_markdown && <Text text={r.reference_markdown} />}
      {r.worked_solution_markdown && r.worked_solution_markdown !== r.reference_markdown && (
        <Text text={r.worked_solution_markdown} />
      )}
      {r.ordering_solution && (
        <ol>
          {r.ordering_solution.map((id) => (
            <li key={id}>
              <Text text={item.ordering_steps!.find((x) => x.id === id)!.text} />
            </li>
          ))}
        </ol>
      )}
      {r.numeric_answer != null && <p>{r.numeric_answer}</p>}
      {!item.choices.length && r.correct_choice_text && (
        <div>
          <strong>{c("Correct", "Richtig")} · </strong>
          <Text text={r.correct_choice_text} />
        </div>
      )}
      {item.choices.map((o) => (
        <div key={o.id}>
          {o.id === r.correct_choice && <strong>{c("Correct", "Richtig")} · </strong>}
          <Text text={o.text} />
          {r.option_explanations?.[o.id] && <Text text={r.option_explanations[o.id]} />}
        </div>
      ))}
    </>
  );
}
export function Checklist({
  reveal: r,
  met,
  setMet,
}: {
  reveal: Reveal;
  met: string[];
  setMet: (values: string[]) => void;
}) {
  const c = useCopy();
  return (
    <>
      <legend>
        {c("Which criteria did you meet?", "Welche Kriterien hast du erfüllt?")} ·{" "}
        {r.criteria_source === "generated"
          ? c("Generated", "Generiert")
          : c("From reference", "Aus Musterlösung")}
      </legend>
      {r.criteria.map((x) => (
        <label key={x.id} className="option">
          <input
            type="checkbox"
            checked={met.includes(x.id)}
            onChange={(e) =>
              setMet(e.target.checked ? [...met, x.id] : met.filter((k) => k !== x.id))
            }
          />
          <div className="criterion">
            <Text text={x.text} />
            <small>
              {x.points} P{x.required ? " · " + c("Required", "Erforderlich") : ""}
            </small>
          </div>
        </label>
      ))}
    </>
  );
}
