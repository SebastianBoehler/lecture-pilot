import { useEffect, useRef } from "react";
import type { Item } from "./types";
import { useCopy } from "./ui";

export const highConfidence = (rating?: number | null) => (rating ?? 0) >= 3;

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
  items,
  disabled,
  submit,
  ratings,
  setRatings,
  worksheet,
}: {
  worksheet?: boolean;
  items: Item[];
  disabled: boolean;
  submit?: () => void;
  ratings: Record<string, number>;
  setRatings: (next: Record<string, number>) => void;
}) {
  const c = useCopy();
  const labels = useConfidenceLabels();
  const heading = useRef<HTMLHeadingElement>(null);
  const paper = !submit;
  useEffect(() => {
    if (!paper) heading.current?.focus();
  }, [paper]);
  return (
    <form
      className="study line"
      onSubmit={(e) => {
        e.preventDefault();
        submit?.();
      }}
    >
      <h3 ref={heading} tabIndex={-1}>
        {c("How confident were you?", "Wie sicher warst du?")}
      </h3>
      <p>
        {paper
          ? c(
              "Rate your confidence or leave it blank.",
              "Gib deine Sicherheit an oder lasse das Feld leer.",
            )
          : c(
              worksheet
                ? "Confidence is optional. You can still change answers until you hand in."
                : "Confidence is optional. Your exam is still open until you submit.",
              worksheet
                ? "Die Einschätzung ist freiwillig. Bis zur Abgabe kannst du Antworten ändern."
                : "Die Einschätzung ist freiwillig. Die Prüfung läuft bis zur Abgabe weiter.",
            )}
      </p>
      <fieldset className="ratings" disabled={disabled}>
        {items.map(({ id, stem }, i) => (
          <label key={id}>
            <span>
              {c("Question", "Aufgabe")} {i + 1}
              {!paper && <small> · {stem}</small>}
            </span>
            <select
              aria-label={c("Confidence", "Sicherheit") + " · " + (i + 1)}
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
        {submit && (
          <button className="primary-button">
            {worksheet
              ? c("Hand in worksheet", "Aufgabenblatt abgeben")
              : c("Submit exam", "Klausur abgeben")}
          </button>
        )}
      </fieldset>
    </form>
  );
}
