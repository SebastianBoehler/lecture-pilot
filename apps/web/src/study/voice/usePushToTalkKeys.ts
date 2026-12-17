// Space as push-to-talk (VOICE-UI-SPEC "Talking and interruption"). Accepted only on the
// talk button or a noninteractive spot of the lesson reading surface (`[data-reading]` in
// the active study view), only while the call can take a turn, and only then is the key
// consumed. Problem statements, answers and the rest of the page keep their own Space. Text
// focus, selections, links, buttons, widgets, dialogs and plots keep their own Space.
import { useLayoutEffect, useRef, type RefObject } from "react";
import type { Phase } from "./voiceReducer";

const READING = "main.course-screen [data-reading]";
const INTERACTIVE =
  "input, textarea, select, button, a, summary, label, dialog, [contenteditable], [role=slider], " +
  "[role=dialog], [role=textbox], [role=button], [tabindex]:not([tabindex='-1']), " +
  ".canvas-viewer, figure, canvas, svg, .conversation";
const TALKABLE: Phase[] = ["ready", "thinking", "speaking", "interrupted"];
export type Owner = "pointer" | "space" | "latch" | null;

/** Whether a Space keydown on `target` may talk; `clicked` is the last pointerdown target
 * (clicking plain text leaves focus, and so the key target, on <body>). */
export function spaceTalks(target: Element | null, clicked: Element | null): boolean {
  if (target?.classList.contains("voice-talk")) return true;
  const spot = target === document.body ? clicked : target;
  if (!spot?.closest(READING) || spot.closest(INTERACTIVE)) return false;
  if (spot.closest("[contenteditable='true']")) return false;
  const selection = document.getSelection();
  return !selection || selection.isCollapsed;
}

export function usePushToTalkKeys(
  phase: Phase,
  owner: RefObject<Owner>,
  calls: RefObject<{ press: () => void; release: () => void; discard: () => void }>,
) {
  const clicked = useRef<Element | null>(null);
  const talkable = TALKABLE.includes(phase) || phase === "talking";
  // Capture the first pointer or Space event as soon as the ready controls appear.
  useLayoutEffect(() => {
    if (!talkable) return;
    const point = (event: PointerEvent) => {
      clicked.current = event.target instanceof Element ? event.target : null;
    };
    const down = (event: KeyboardEvent) => {
      if (event.key === "Escape" && owner.current) return calls.current.discard();
      if (event.key !== " " || event.repeat || event.isComposing) return;
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || owner.current) return;
      const target = event.target instanceof Element ? event.target : null;
      if (!spaceTalks(target, clicked.current)) return;
      event.preventDefault();
      owner.current = "space";
      calls.current.press();
    };
    const up = (event: KeyboardEvent) => {
      if (event.key !== " " || owner.current !== "space") return;
      event.preventDefault();
      calls.current.release();
    };
    document.addEventListener("pointerdown", point, true);
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      document.removeEventListener("pointerdown", point, true);
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  }, [talkable, owner, calls]);
}
