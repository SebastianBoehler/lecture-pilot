import { lazy, Suspense, useId, useRef, useState } from "react";
import { MathText } from "../canvas/MathText";
import { Images } from "./Images";
import type { Item, Choice } from "./types";
import type { Draft } from "./attemptTypes";
import { useCopy } from "./ui";
const Formula = lazy(() => import("./Formula"));
export function Text({ text }: { text: string }) {
  return <MathText text={text} mode="block" highlightedText={null} allowLinks={false} />;
}
export function Stem({ item }: { item: Item }) {
  return (
    <div className="stem">
      <Text text={item.stem} />
      {item.form !== "ordering" &&
        item.subparts.map((p) => (
          <div key={p.label}>
            <strong>{p.label}</strong>
            <Text text={p.stem} />
          </div>
        ))}
    </div>
  );
}
// The public item schema reserves choices for MCQ. Ordering uses labelled subparts.
export function options(item: Item): Choice[] {
  return item.form === "ordering"
    ? item.subparts.map((part) => ({ id: part.label, text: part.stem }))
    : item.choices;
}
export function emptyDraft(item: Item): Draft {
  return {
    images: [],
    could_not_start: false,
    ordering: item.form === "ordering" ? options(item).map((x) => x.id) : undefined,
  };
}
export function hasAnswer(d: Draft) {
  return !!(
    d.choice ||
    d.ordering?.length ||
    d.numeric?.trim() ||
    d.markdown?.trim() ||
    d.images.length
  );
}
export function AnswerEditor({
  item,
  draft,
  onChange,
}: {
  item: Item;
  draft: Draft;
  onChange: (d: Draft) => void;
}) {
  const c = useCopy();
  const group = useId();
  const [formula, setFormula] = useState(false);
  const field = useRef<HTMLTextAreaElement>(null);
  function change(value: Partial<Draft>) {
    onChange({ ...draft, ...value });
  }
  function insert(math: string) {
    const text = field.current!;
    text.setRangeText(math, text.selectionStart, text.selectionEnd, "end");
    change({ markdown: text.value });
    text.focus();
  }
  if (item.form === "mcq")
    return (
      <div>
        {item.choices.map((o) => (
          <label key={o.id} className="option">
            <input
              type="radio"
              name={group}
              checked={draft.choice === o.id}
              onChange={() => change({ choice: o.id })}
            />
            <MathText text={o.text} highlightedText={null} allowLinks={false} />
          </label>
        ))}
      </div>
    );
  if (item.form === "numeric")
    return (
      <label>
        {c("Numeric answer", "Zahlenwert")}{" "}
        <input
          inputMode="decimal"
          value={draft.numeric ?? ""}
          onChange={(e) => change({ numeric: e.target.value })}
        />
      </label>
    );
  if (item.form === "ordering")
    return (
      <Ordering
        choices={options(item)}
        order={draft.ordering ?? []}
        change={(ordering) => change({ ordering })}
      />
    );
  return (
    <>
      <textarea
        ref={field}
        rows={5}
        aria-label={c("Your answer", "Deine Antwort")}
        placeholder={c(
          "Write your reasoning in Markdown or LaTeX…",
          "Schreibe deinen Lösungsweg in Markdown oder LaTeX…",
        )}
        value={draft.markdown ?? ""}
        onChange={(e) => change({ markdown: e.target.value })}
      />
      <div className="row">
        <button aria-pressed={formula} onClick={() => setFormula(!formula)}>
          {c("Formula", "Formel")}
        </button>
        {draft.markdown && (
          <details>
            <summary>{c("Preview", "Vorschau")}</summary>
            <Text text={draft.markdown} />
          </details>
        )}
      </div>
      {formula && (
        <Suspense>
          <Formula insert={insert} />
        </Suspense>
      )}
      <Images files={draft.images} onChange={(images) => change({ images })} />
    </>
  );
}
function Ordering({
  choices,
  order,
  change,
}: {
  choices: Choice[];
  order: string[];
  change: (ids: string[]) => void;
}) {
  const c = useCopy();
  function move(i: number, to: number) {
    if (to === i || to < 0 || to >= order.length) return;
    const ids = [...order];
    ids.splice(to, 0, ...ids.splice(i, 1));
    change(ids);
  }
  if (!order.length)
    return <p role="alert">{c("Missing ordering steps.", "Schritte zum Sortieren fehlen.")}</p>;
  return (
    <ol aria-live="polite">
      {order.map((id, i) => (
        <li data-position={i} key={id}>
          <div className="row">
            <button
              className="drag"
              aria-label={c("Move step ", "Schritt verschieben ") + (i + 1)}
              onKeyDown={(e) => {
                if (["ArrowUp", "ArrowDown"].includes(e.key)) {
                  e.preventDefault();
                  move(i, i + (e.key === "ArrowUp" ? -1 : 1));
                }
              }}
              onPointerDown={(e) => e.currentTarget.setPointerCapture(e.pointerId)}
              onPointerUp={(e) => {
                const target = document
                  .elementFromPoint(e.clientX, e.clientY)
                  ?.closest<HTMLElement>("[data-position]");
                if (target && target.parentElement === e.currentTarget.closest("ol"))
                  move(i, Number(target.dataset.position));
              }}
            >
              ⠿
            </button>
            <MathText
              highlightedText={null}
              text={choices.find((x) => x.id === id)!.text}
              allowLinks={false}
            />
            <button
              disabled={!i}
              aria-label={c("Move up", "Nach oben") + " " + (i + 1)}
              onClick={() => move(i, i - 1)}
            >
              ↑
            </button>
            <button
              disabled={i === order.length - 1}
              aria-label={c("Move down", "Nach unten") + " " + (i + 1)}
              onClick={() => move(i, i + 1)}
            >
              ↓
            </button>
          </div>
        </li>
      ))}
    </ol>
  );
}
