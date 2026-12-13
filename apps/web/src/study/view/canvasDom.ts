// DOM side of canvas commands: resolve lesson targets without focusing them, find an exact
// quote as a Range, mark it, and check that something is actually visible in the
// unobscured viewport (below the header, above a bottom dock). Payload text is only ever
// compared as text; it never becomes HTML or a selector.
import { findTarget } from "../canvasTargets";

const HIGHLIGHT = "lp-canvas";
const SKIP = "*_`#>$\\[]";
const TYPOGRAPHY: Record<string, string> = {
  "“": '"', "”": '"', "„": '"', "‘": "'", "’": "'", "–": "-", "—": "-",
}; // prettier-ignore
let owned = 0; // timestamp of our own last scroll

export function lessonRoot(conceptId: string, revision: string): HTMLElement | null {
  const root = findTarget("lesson", conceptId);
  const stored = root?.dataset.revision;
  // The lesson route and the command format the same instant differently (Z vs +00:00).
  return root && stored && Date.parse(stored) === Date.parse(revision) ? root : null;
}

function sectionIndex(target: string) {
  const match = /^section-(\d+)$/.exec(target);
  return match ? Number(match[1]) - 1 : null;
}

/** The element to show for `section-<n>` (its heading) or a component id. */
export function resolveTarget(root: HTMLElement, target: string): HTMLElement | null {
  const index = sectionIndex(target);
  if (index === null) {
    const block = findTarget("block", target);
    return block && root.contains(block) ? block : null;
  }
  return root.querySelectorAll<HTMLElement>(".reading h2")[index] ?? null;
}

function textNodes(root: HTMLElement, target: string): Text[] {
  const index = sectionIndex(target);
  const scope = index === null ? resolveTarget(root, target) : root;
  if (!scope) return [];
  const headings = [...root.querySelectorAll<HTMLElement>(".reading h2")];
  const start = index === null ? null : headings[index];
  if (index !== null && !start) return [];
  const end = index === null ? null : headings[index + 1];
  const walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT);
  const nodes: Text[] = [];
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    if (node.parentElement?.closest(".katex, script, style")) continue;
    if (start && start.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_PRECEDING) continue;
    if (end && end.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING) break;
    nodes.push(node as Text);
  }
  return nodes;
}

function normalize(text: string, emit: (char: string, at: number) => void, last = " ") {
  for (let at = 0; at < text.length; at++) {
    let char = TYPOGRAPHY[text[at]] ?? text[at];
    if (SKIP.includes(char)) char = " ";
    if (/\s/.test(char)) {
      if (last !== " ") emit(" ", at);
      last = " ";
    } else {
      last = char.toLowerCase();
      emit(last, at);
    }
  }
  return last;
}

/** The `occurrence`-th match of `quote` in the target's visible text, or null. */
export function findQuote(root: HTMLElement, target: string, quote: string, occurrence = 1) {
  let needle = "";
  normalize(quote, (char) => (needle += char));
  needle = needle.trim();
  if (!needle) return null;
  let hay = "";
  const map: [Text, number][] = [];
  let last = " ";
  for (const node of textNodes(root, target)) {
    last = normalize(node.data, (char, at) => {
      hay += char;
      map.push([node, at]);
    }, last); // prettier-ignore
  }
  let from = -1;
  for (let n = 0; n < occurrence; n++) {
    from = hay.indexOf(needle, from + 1);
    if (from < 0) return null;
  }
  const [startNode, startAt] = map[from];
  const [endNode, endAt] = map[from + needle.length - 1];
  const range = document.createRange();
  range.setStart(startNode, startAt);
  range.setEnd(endNode, endAt + 1);
  return range;
}

type Marked = { clear: () => void; rect: () => DOMRect };
/** Marks a range with the CSS highlight API, or a <mark> where it is unsupported. */
export function mark(range: Range): Marked | null {
  const registry = (globalThis.CSS as { highlights?: Map<string, unknown> } | undefined)
    ?.highlights;
  const Highlight = (globalThis as { Highlight?: new (r: Range) => unknown }).Highlight;
  if (registry && Highlight) {
    registry.set(HIGHLIGHT, new Highlight(range));
    return { clear: () => registry.delete(HIGHLIGHT), rect: () => range.getBoundingClientRect() };
  }
  const element = document.createElement("mark");
  element.className = "canvas-mark";
  try {
    range.surroundContents(element);
  } catch {
    return null; // crosses element boundaries: the caller falls back to the block ring
  }
  return {
    clear: () => element.replaceWith(...element.childNodes),
    rect: () => element.getBoundingClientRect(),
  };
}

export function ring(element: HTMLElement, reduced: boolean) {
  element.classList.remove("canvas-ring", "canvas-ring-static");
  void element.offsetWidth;
  element.classList.add(reduced ? "canvas-ring-static" : "canvas-ring");
  window.setTimeout(() => element.classList.remove("canvas-ring", "canvas-ring-static"), 4_000);
}

export function readingPane() {
  const pane = document.querySelector<HTMLElement>(".session-layout > main");
  return pane && getComputedStyle(pane).overflowY === "auto" ? pane : null;
}

export function unobscured() {
  const header = document.querySelector("header")?.getBoundingClientRect().bottom ?? 0;
  const dock = document.querySelector<HTMLElement>(".conversation");
  const docked = dock && (readingPane() || getComputedStyle(dock).position === "fixed");
  const bottom = docked ? dock.getBoundingClientRect().top : window.innerHeight;
  return { top: Math.max(0, header) + 16, bottom: bottom - 16 };
}

export function isVisible(rect: DOMRect) {
  const view = unobscured();
  return rect.height > 0 && rect.bottom > view.top && rect.top < view.bottom;
}

/** Scroll once, instantly, only when the target is outside the unobscured viewport. */
export function reveal(rect: DOMRect) {
  if (isVisible(rect)) return;
  const view = unobscured();
  const tall = rect.height > view.bottom - view.top;
  const delta = tall || rect.top < view.top ? rect.top - view.top : rect.bottom - view.bottom;
  owned = performance.now();
  (readingPane() ?? window).scrollBy({ top: delta, behavior: "instant" as ScrollBehavior });
}

/** True while a scroll is the one we just caused (it must not pause following). */
export const ownScroll = () => performance.now() - owned < 250;

export const painted = () =>
  new Promise<void>((done) => requestAnimationFrame(() => requestAnimationFrame(() => done())));
