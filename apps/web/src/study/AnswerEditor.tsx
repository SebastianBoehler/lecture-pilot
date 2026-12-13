import { lazy, Suspense, useId, useRef, useState } from "react";
import { MathText } from "../canvas/MathText";
import type { Item, Choice } from "./types";
import type { Draft } from "./attemptTypes";
import { useCopy } from "./ui";

const Images = lazy(() => import("./Images"));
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
export function options(item: Item): Choice[] {
  return item.form === "ordering" ? (item.ordering_steps ?? []) : item.choices;
}
export function emptyDraft(): Draft {
  return { images: [], could_not_start: false };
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
  variant,
  onInk,
  draftKey,
  onChange,
}: {
  item: Item;
  draft: Draft;
  variant?: string;
  onInk: (dirty: boolean) => void;
  draftKey?: string;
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
  if (item.form === "mcq" && (variant ?? item.variant) !== "without_choices")
    return (
      <fieldset>
        <legend className="visually-hidden">{item.stem}</legend>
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
      </fieldset>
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
        order={draft.ordering?.length ? draft.ordering : options(item).map((step) => step.id)}
        confirmed={!!draft.ordering?.length}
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
      <Suspense>
        <Images
          draftKey={draftKey}
          onInk={onInk}
          files={draft.images}
          onChange={(images) => change({ images })}
        />
      </Suspense>
    </>
  );
}
function Ordering({
  choices,
  order,
  confirmed,
  change,
}: {
  choices: Choice[];
  order: string[];
  confirmed: boolean;
  change: (ids: string[]) => void;
}) {
  const c = useCopy();
  const [message, announce] = useState("");
  function move(i: number, to: number) {
    if (to === i || to < 0 || to >= order.length) return;
    const ids = [...order];
    ids.splice(to, 0, ...ids.splice(i, 1));
    announce(
      c(
        "Step " + (i + 1) + " moved to position " + (to + 1),
        "Schritt " + (i + 1) + " auf Position " + (to + 1) + " verschoben",
      ),
    );
    change(ids);
  }
  if (!order.length)
    return <p role="alert">{c("Missing ordering steps.", "Schritte zum Sortieren fehlen.")}</p>;
  return (
    <>
      <ol>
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
      <span className="visually-hidden" role="status">
        {message}
      </span>
      {!confirmed && (
        <button onClick={() => change(order)}>
          {c("Keep this order", "Reihenfolge beibehalten")}
        </button>
      )}
    </>
  );
}
