// One processor for canvas commands from text chat and voice (VOICE-UI-SPEC "Canvas").
// Commands run in arrival order, once per id. One annotation and one viewer at most. A
// voice command is acknowledged exactly once: "shown" only after its own target (a lesson's
// heading, the exact quote, the viewer) is painted and visible, "deferred" while the learner
// has paused following (a later resume shows it without a second ack), else "failed".
// reset() starts a new generation: work from an older one stops after its next await,
// never paints, navigates or acknowledges.
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import type { Go } from "../../shell/appRoute";
import type { CanvasCommand } from "../voice/voiceTypes";
import { findQuote, isVisible, lessonRoot, mark, ownScroll, painted } from "./canvasDom";
import { readingPane, resolveTarget, reveal, ring } from "./canvasDom";

export type ViewStatus = "pending" | "shown" | "paused" | "unavailable" | "failed" | "ack_failed";
export type ViewEntry = { command: CanvasCommand; status: ViewStatus; at: number };
export type Ack = (status: "shown" | "deferred" | "failed") => Promise<void>;
export type Viewer = {
  command: Extract<CanvasCommand, { type: "open_page" | "show_plot" }>;
  ready: (element: HTMLElement) => void;
  failed: () => void;
};
const WAIT_MS = 8_000;
const SCROLL_KEYS = new Set(["PageUp", "PageDown", "ArrowUp", "ArrowDown", "Home", "End"]);
type Outcome = ViewStatus | "stale";
const reducedMotion = () => !!window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

async function until<T>(probe: () => T | null, ms = WAIT_MS): Promise<T | null> {
  const end = performance.now() + ms;
  for (let found = probe(); performance.now() < end; found = probe()) {
    if (found) return found;
    await new Promise((done) => setTimeout(done, 50));
  }
  return probe();
}

export function useCanvasCommands(cid: string | undefined, go: Go | undefined) {
  const [views, setViews] = useState<ViewEntry[]>([]);
  const [following, setFollowingState] = useState(true);
  const [viewer, setViewer] = useState<Viewer | null>(null);
  const followingRef = useRef(true);
  const seen = useRef(new Set<string>());
  const annotation = useRef<(() => void) | null>(null);
  const shown = useRef<Viewer["command"][]>([]);
  const deferred = useRef<CanvasCommand | null>(null);
  const origin = useRef<number | null>(null);
  const queue = useRef(Promise.resolve());
  const generation = useRef(0); // reset() drops queued work
  const target = useRef({ cid, go });
  useLayoutEffect(() => {
    target.current = { cid, go };
  });

  const setFollowing = useCallback((on: boolean) => {
    followingRef.current = on;
    setFollowingState(on);
  }, []);
  const status = (id: string, next: ViewStatus) =>
    setViews((all) => all.map((v) => (v.command.id === id ? { ...v, status: next } : v)));
  const clearAnnotation = () => {
    annotation.current?.();
    annotation.current = null;
  };

  useEffect(() => {
    const pause = () => {
      if (!ownScroll() && followingRef.current) setFollowing(false);
    };
    const key = (event: KeyboardEvent) => SCROLL_KEYS.has(event.key) && pause();
    const select = () => {
      const selection = document.getSelection();
      if (selection && !selection.isCollapsed) pause();
    };
    window.addEventListener("wheel", pause, { passive: true });
    window.addEventListener("touchmove", pause, { passive: true });
    window.addEventListener("keydown", key);
    document.addEventListener("selectionchange", select);
    return () => {
      window.removeEventListener("wheel", pause);
      window.removeEventListener("touchmove", pause);
      window.removeEventListener("keydown", key);
      document.removeEventListener("selectionchange", select);
    };
  }, [setFollowing]);

  const present = useCallback(async (command: CanvasCommand, gen: number): Promise<Outcome> => {
    const stale = () => gen !== generation.current;
    if (stale()) return "stale";
    origin.current ??= readingPane()?.scrollTop ?? window.scrollY;
    if (command.type === "open_page" || command.type === "show_plot") {
      clearAnnotation();
      return new Promise((resolve) => {
        const timer = setTimeout(() => resolve(stale() ? "stale" : "failed"), WAIT_MS);
        setViewer({
          command,
          ready: (element) =>
            void painted().then(() => {
              clearTimeout(timer);
              if (stale()) return resolve("stale");
              resolve(isVisible(element.getBoundingClientRect()) ? "shown" : "failed");
            }),
          failed: () => {
            clearTimeout(timer);
            resolve("failed");
          },
        });
        shown.current.push(command);
      });
    }
    const { concept_id, revision } = command.payload;
    if (command.type === "open_lesson") {
      clearAnnotation();
      setViewer(null);
      const { cid: course, go: navigate } = target.current;
      if (!lessonRoot(concept_id, revision)) {
        if (!course || !navigate) return "unavailable";
        navigate({ view: "lesson", courseId: course, conceptId: concept_id });
      }
      const root = await until(() => lessonRoot(concept_id, revision));
      if (stale()) return "stale";
      if (!root) return "unavailable";
      if (!followingRef.current) return "paused"; // the learner moved while it loaded
      const heading = root.querySelector<HTMLElement>("h1, h2");
      if (!heading) return "unavailable"; // never the lesson body in place of its heading
      reveal(heading.getBoundingClientRect());
      await painted();
      if (stale()) return "stale";
      return isVisible(heading.getBoundingClientRect()) ? "shown" : "failed";
    }
    const root = await until(() => lessonRoot(concept_id, revision), 1_500);
    if (stale()) return "stale";
    if (!root) return "unavailable";
    if (!followingRef.current) return "paused";
    const block = command.type === "focus" ? command.payload.target : command.payload.block_id;
    const element = resolveTarget(root, block);
    if (!element) return "unavailable";
    clearAnnotation();
    setViewer(null);
    if (command.type === "focus") {
      reveal(element.getBoundingClientRect());
      ring(element, reducedMotion());
      annotation.current = () => element.classList.remove("canvas-ring", "canvas-ring-static");
      await painted();
      if (stale()) return "stale";
      return isVisible(element.getBoundingClientRect()) ? "shown" : "failed";
    }
    const { quote, occurrence } = command.payload;
    const range = findQuote(root, block, quote, occurrence);
    if (!range) return "unavailable";
    const marked = mark(range);
    if (!marked) return "unavailable"; // never a block ring in place of the exact quote
    annotation.current = marked.clear;
    reveal(marked.rect());
    await painted();
    if (stale()) return "stale";
    return isVisible(marked.rect()) ? "shown" : "failed";
  }, []);

  const run = useCallback(
    async (command: CanvasCommand, gen: number, ack?: Ack) => {
      const result = followingRef.current
        ? await present(command, gen).catch((): Outcome => "failed")
        : "paused";
      if (result === "stale" || gen !== generation.current) return; // reset: no paint, no ack
      status(command.id, result);
      if (result === "paused") {
        deferred.current = command; // resume shows it; the deferral was its one ack
        await ack?.("deferred").catch(() => status(command.id, "ack_failed"));
        return;
      }
      if (!ack) return;
      const reply = result === "shown" ? ack("shown") : ack("failed");
      await reply.catch(() => status(command.id, "ack_failed"));
    },
    [present],
  );

  /** A new command from a stream. Duplicates (same id) are ignored. */
  const receive = useCallback(
    (command: CanvasCommand, ack?: Ack) => {
      if (seen.current.has(command.id)) return;
      seen.current.add(command.id);
      setViews((all) => [...all, { command, status: "pending", at: Date.now() }]);
      const mine = generation.current;
      queue.current = queue.current.then(() => run(command, mine, ack));
    },
    [run],
  );

  /** A chip click: repeat the view once; never the tool, billing or acknowledgement. */
  const revisit = useCallback(
    (command: CanvasCommand) => {
      const mine = generation.current;
      queue.current = queue.current.then(async () => {
        const result = await present(command, mine).catch((): Outcome => "failed");
        if (result !== "shown" && result !== "stale") status(command.id, result);
      });
    },
    [present],
  );

  const resume = useCallback(() => {
    setFollowing(true);
    const latest = deferred.current;
    deferred.current = null;
    const mine = generation.current;
    if (latest) queue.current = queue.current.then(() => run(latest, mine)); // no second ack
  }, [run, setFollowing]);

  const close = useCallback(() => {
    setViewer(null);
    setFollowing(false);
  }, [setFollowing]);

  const undo = useCallback(() => {
    shown.current.pop();
    const previous = shown.current.pop();
    if (previous) void present(previous, generation.current);
    else setViewer(null);
  }, [present]);

  const returnToWork = useCallback(() => {
    clearAnnotation();
    setViewer(null);
    setFollowing(false);
    if (origin.current !== null)
      (readingPane() ?? window).scrollTo({ top: origin.current, behavior: "instant" });
    origin.current = null;
  }, [setFollowing]);

  const reset = useCallback(() => {
    generation.current += 1;
    clearAnnotation();
    setViewer(null);
    setViews([]);
    seen.current.clear();
    shown.current = [];
    deferred.current = null;
    origin.current = null;
    setFollowing(true);
  }, [setFollowing]);

  return {
    views,
    viewer,
    following,
    receive,
    revisit,
    pause: () => setFollowing(false),
    resume,
    close,
    undo,
    returnToWork,
    reset,
  };
}
export type CanvasControl = ReturnType<typeof useCanvasCommands>;
