import { useEffect, useRef } from "react";
import { useCopy } from "./ui";

export function useReviewHeading(index: number) {
  const heading = useRef<HTMLHeadingElement>(null);
  const previous = useRef(index);
  useEffect(() => {
    if (index !== previous.current) heading.current?.focus();
    previous.current = index;
  }, [index]);
  return heading;
}

export function QuestionJump({
  statuses,
  label,
  index,
  select,
  disabled,
}: {
  statuses: string[];
  label: string;
  index?: number;
  select: (i: number) => void;
  disabled?: boolean;
}) {
  const c = useCopy();
  const question = (i: number) => c("Question ", "Aufgabe ") + (i + 1);
  return (
    <>
      {statuses.length > 5 && (
        <select
          className="question-picker"
          aria-label={c("Go to question", "Zur Aufgabe")}
          disabled={disabled}
          value={index ?? ""}
          onChange={(event) => select(Number(event.target.value))}
        >
          {index === undefined && (
            <option disabled value="">
              {c("Go to question", "Zur Aufgabe")}
            </option>
          )}
          {statuses.map((status, i) => (
            <option value={i} key={i}>
              {question(i)} · {status}
            </option>
          ))}
        </select>
      )}
      <nav className="exam-jump" aria-label={label}>
        {statuses.map((status, i) => (
          <button
            key={i}
            disabled={disabled}
            aria-current={index === i ? "step" : undefined}
            onClick={() => select(i)}
          >
            {question(i)} <span>{status}</span>
          </button>
        ))}
      </nav>
    </>
  );
}
