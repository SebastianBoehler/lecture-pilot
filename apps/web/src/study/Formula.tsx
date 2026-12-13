import { useEffect, useRef } from "react";
import { MathfieldElement } from "mathlive";
import "mathlive/fonts.css";
import { useCopy } from "./ui";

MathfieldElement.fontsDirectory = null;
MathfieldElement.soundsDirectory = null;

export default function Formula({ insert }: { insert: (latex: string) => void }) {
  const c = useCopy();
  const container = useRef<HTMLDivElement>(null);
  const field = useRef<MathfieldElement | null>(null);
  const label = c("Formula", "Formel");
  useEffect(() => {
    const math = new MathfieldElement();
    math.setAttribute("aria-label", label);
    field.current = math;
    container.current?.append(math);
    math.focus();
    return () => math.remove();
  }, [label]);
  return (
    <div className="row">
      <div ref={container} />
      <button
        type="button"
        onClick={() => {
          const math = field.current;
          if (math?.value) {
            insert("$" + math.value + "$");
            math.value = "";
          }
        }}
      >
        {c("Insert formula", "Formel einfügen")}
      </button>
    </div>
  );
}
