import { lazy, Suspense, useId, useRef, useState } from "react";
import { MathText } from "../canvas/MathText";
import type { Item, Choice } from "./types";
import type { Draft } from "./attemptTypes";
import { useCopy } from "./ui";

const Images = lazy(() => import("./Images"));
const Formula = lazy(() => import("./Formula"));
export function Text({ text }: { text: string }) {
  return (
    <div className="reading">
      <MathText text={text} mode="block" highlightedText={null} allowLinks={false} />
    </div>
  );
}
export function Stem({ item }: { item: Item }) {
  return (
    <div className="stem">
      <Text text={item.stem.replace(/\n(?=\(\([a-z]\)\))/gi, "  \n")} />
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
type EditorProps = {
  item: Item;
  draft: Draft;
  variant?: string;
  onInk: (dirty: boolean) => void;
  draftKey?: string;
  onChange: (d: Draft) => void;
};
type FormProps = Pick<EditorProps, "item" | "draft"> & { change: (value: Partial<Draft>) => void };
/** A spoken label for a stem: math delimiters and TeX backslashes dropped. */
export function plainStem(stem: string): string {
  return stem
    .replace(/\\[()[\]]|\$+/g, "")
    .replace(/\\([a-zA-Z]+)/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}
export function MultipleChoice({ item, draft, change }: FormProps) {
  const group = useId();
  return (
    <fieldset>
      <legend className="visually-hidden">{plainStem(item.stem)}</legend>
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
}
function Numeric({ item, draft, change }: FormProps) {
  const expression = item.final_answer === "expression";
  const c = useCopy();
  return (
    <label className="inline-field">
      {expression
        ? c("Final expression", "Endergebnis als Term")
        : c("Numeric answer", "Zahlenwert")}
      <input
        inputMode={expression ? "text" : "decimal"}
        value={draft.numeric ?? ""}
        onChange={(e) => change({ numeric: e.target.value })}
      />
    </label>
  );
}
function Ordered({ item, draft, change }: FormProps) {
  return (
    <Ordering
      choices={options(item)}
      order={draft.ordering?.length ? draft.ordering : options(item).map((step) => step.id)}
      confirmed={!!draft.ordering?.length}
      change={(ordering) => change({ ordering })}
    />
  );
}
const forms = {
  mcq: MultipleChoice,
  numeric: Numeric,
  ordering: Ordered,
  recall: null,
  explain: null,
  free_response: null,
  derivation: null,
} satisfies Record<Item["form"], React.ComponentType<FormProps> | null>;
export function AnswerEditor({ item, draft, variant, onInk, draftKey, onChange }: EditorProps) {
  const c = useCopy();
  const Form =
    item.form === "mcq" && (variant ?? item.variant) === "without_choices"
      ? null
      : item.final_answer
        ? Numeric
        : forms[item.form];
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
  const control = Form && <Form item={item} draft={draft} change={change} />;
  if (item.form === "ordering") return control;
  const label = item.asks_working
    ? c("Show your working", "Zeige deinen Lösungsweg")
    : Form
      ? c("Working (optional)", "Lösungsweg (optional)")
      : c("Your answer", "Deine Antwort");
  return (
    <>
      {control}
      <label>
        {label}
        <textarea
          ref={field}
          rows={Form && !item.asks_working ? 2 : 5}
          aria-label={label}
          placeholder={c(
            item.asks_working ? "Your steps count towards the grade." : "Write here…",
            item.asks_working ? "Deine Schritte zählen für die Bewertung." : "Hier schreiben…",
          )}
          value={draft.markdown ?? ""}
          onChange={(e) => change({ markdown: e.target.value })}
        />
      </label>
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
