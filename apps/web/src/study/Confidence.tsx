import { useEffect, useRef } from "react";
import { useCopy } from "./ui";

export function useConfidenceLabels() {
  const c = useCopy();
  return [
    c("Guessing", "Geraten"),
    c("Unsure", "Unsicher"),
    c("Fairly sure", "Ziemlich sicher"),
    c("Very sure", "Sehr sicher"),
  ];
}

export function Confidence({
  ids,
  disabled,
  submit,
  ratings,
  setRatings,
  paper = false,
}: {
  ids: string[];
  disabled: boolean;
  submit: () => void;
  ratings: Record<string, number>;
  setRatings: (next: Record<string, number>) => void;
  paper?: boolean;
}) {
  const c = useCopy();
  const labels = useConfidenceLabels();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  return (
    <form
      className="study line"
      onSubmit={(e) => {
        e.preventDefault();
        submit();
      }}
    >
      <h3 ref={heading} tabIndex={-1}>
        {c("How confident were you?", "Wie sicher warst du?")}
      </h3>
      <p>
        {c(
          "Your answers are locked. Rate each question before feedback or leave it unrated.",
          "Die Antworten sind gesperrt. Bewerte deine Sicherheit vor der Rückmeldung oder lasse das Feld leer.",
        )}
      </p>
      <fieldset className="row" disabled={disabled}>
        {ids.map((id, i) => (
          <label key={id}>
            {c("Confidence", "Sicherheit")} · {i + 1}{" "}
            <select
              name={id}
              value={ratings[id] ?? ""}
              onChange={(e) => {
                const next = { ...ratings };
                if (e.target.value) next[id] = Number(e.target.value);
                else delete next[id];
                setRatings(next);
              }}
            >
              <option value="">{c("Unrated", "Keine Angabe")}</option>
              {labels.map((label, j) => (
                <option key={label} value={j + 1}>
                  {j + 1} · {label}
                </option>
              ))}
            </select>
          </label>
        ))}
        <button className="primary-button">
          {paper
            ? c("Reveal criteria", "Kriterien anzeigen")
            : c("Show results", "Ergebnisse anzeigen")}
        </button>
      </fieldset>
    </form>
  );
}
