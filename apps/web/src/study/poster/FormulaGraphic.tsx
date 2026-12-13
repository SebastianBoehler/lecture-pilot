import { useLayoutEffect, useRef, useState } from "react";
import { Text } from "../AnswerEditor";

const FULL = 32; // px in the 500×180 poster box
const SMALLEST = 12;

/** Puts each `\quad`-separated formula on its own line, then shrinks the type until every line
 * fits the poster box: a display formula never wraps, so without this it is cut off. */
export function FormulaGraphic({ tex }: { tex: string }) {
  const lines = tex
    .split(/,?\s*\\q?quad\b\s*/)
    .map((line) => line.trim())
    .filter(Boolean);
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState(FULL);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el?.clientWidth || !el.clientHeight) return; // not laid out (hidden or a test DOM)
    const fit = () => {
      const widest = Math.max(
        0,
        ...[...el.querySelectorAll<HTMLElement>(".katex")].map((k) => k.scrollWidth),
      );
      const over = Math.max(widest / el.clientWidth, el.scrollHeight / el.clientHeight);
      if (over > 1.01) setSize((s) => Math.max(SMALLEST, Math.floor(s / over)));
    };
    fit();
    document.fonts?.ready.then(fit).catch(() => undefined);
  }, [tex, size]);
  return (
    <svg viewBox="0 0 500 180">
      <foreignObject width="500" height="180">
        <div className="poster-math" ref={box} style={{ fontSize: size }}>
          <Text text={lines.map((line) => "$$\n" + line + "\n$$").join("\n\n")} />
        </div>
      </foreignObject>
    </svg>
  );
}
