import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
  type ComponentProps,
} from "react";
import { Tutor } from "./Tutor";
import type { Entry, Thread } from "./Transcript";
import { useCanvasCommands } from "./view/useCanvasCommands";
import { CanvasViewer } from "./view/CanvasViewer";
import { useVoiceCall } from "./voice/useVoiceCall";
import { isBusy } from "./voice/voiceReducer";
import type { Go } from "../shell/appRoute";
import "./session.css";
import "./view/canvas.css";

type Scope = Omit<ComponentProps<typeof Tutor>, "thread" | "update" | "voice" | "canvas"> & {
  go?: Go;
};
const Dock = createContext<((scope: Scope | null) => void) | null>(null);
const keyOf = (scope: Scope) => JSON.stringify([scope.cid, scope.scope]);

// Keep the lesson links below the closed dock even when translated controls wrap.
function measureDock(dock: HTMLElement | null) {
  if (!dock || typeof ResizeObserver !== "function") return;
  const layout = dock.parentElement!;
  const observer = new ResizeObserver(() =>
    layout.style.setProperty("--dock-height", dock.offsetHeight + "px"),
  );
  observer.observe(dock);
  return () => {
    observer.disconnect();
    layout.style.removeProperty("--dock-height");
  };
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [active, setActive] = useState<Scope | null>(null);
  const [threads, setThreads] = useState(() => new Map<string, Thread>());
  const [call, setCall] = useState<{ key: string; scope: Scope } | null>(null);
  const carry = useRef<string | null>(null); // concept an authorized open_lesson moves to
  const activeKey = active && keyOf(active);
  const canvas = useCanvasCommands(active?.cid ?? call?.scope.cid, active?.go ?? call?.scope.go);
  const update = useCallback((key: string, change: (thread: Thread) => Thread) => {
    setThreads((all) => new Map(all).set(key, change(all.get(key) ?? { entries: [] })));
  }, []);
  const voice = useVoiceCall({
    onCommand: (command, ack) => {
      if (command.type === "open_lesson") carry.current = command.payload.concept_id;
      canvas.receive(command, ack);
    },
    onConnected: ({ historyId }) => {
      if (call) update(call.key, (t) => ({ ...t, historyId }));
    },
  });
  const busy = isBusy(voice.state.phase);
  const shownKey = busy && call ? call.key : activeKey;
  const shown = busy && call ? call.scope : active;

  // Keep the finished call's final captions in its thread (live ones render from the call).
  const committed = useRef(new Set<string>());
  const voiceId = voice.state.voiceId;
  useEffect(() => {
    if (busy || !call || !voiceId || committed.current.has(voiceId)) return;
    committed.current.add(voiceId);
    // Tutor speech only once confirmed as heard (else it is shown as interrupted).
    const finals: Entry[] = voice.state.captions
      .filter((c) => (c.role === "user" ? c.final : c.played || c.interrupted))
      .map((c) => ({ ...c, kind: "voice", call: voiceId }));
    if (finals.length) update(call.key, (t) => ({ ...t, entries: [...t.entries, ...finals] }));
  }, [busy, call, voiceId, voice.state.captions, update]);

  // Leaving the call's scope ends it, except for the lesson an open_lesson moved to.
  const latest = useRef({ busy, call, active, end: voice.end });
  useLayoutEffect(() => {
    latest.current = { busy, call, active, end: voice.end };
  });
  useEffect(() => {
    const now = latest.current;
    if (!now.busy || !now.call || activeKey === now.call.key) return;
    const target = now.active?.scope;
    if (target && "concept_id" in target && target.concept_id === carry.current) return;
    const timer = window.setTimeout(() => {
      const later = latest.current;
      if (later.busy && later.call && later.active && keyOf(later.active) === later.call.key)
        return;
      later.end("hangup");
    }, 1_000); // an authorized navigation briefly unmounts the old scope
    return () => window.clearTimeout(timer);
  }, [activeKey]);
  // A page that blocks the tutor (commit, exam gate) stops the call at once.
  useEffect(() => {
    if (busy && call && activeKey === call.key && active?.blocked) voice.end("answer_committed");
  }, [busy, call, activeKey, active?.blocked, voice]);
  // A new conversation starts with a clean canvas.
  const resetCanvas = canvas.reset;
  useEffect(() => {
    if (!busy) resetCanvas();
  }, [shownKey, busy, resetCanvas]);

  const startCall = (scope: Scope, request: { assisted?: boolean; attempts?: string[] }) => {
    const key = keyOf(scope);
    committed.current.clear();
    carry.current = null;
    setCall({ key, scope });
    voice.start(scope.cid, {
      ...scope.scope,
      history_id: threads.get(key)?.historyId,
      assisted: request.assisted,
      assisted_attempts: request.attempts,
    });
  };
  return (
    <Dock.Provider value={setActive}>
      <div className={shown ? "session-layout" : "session-idle"}>
        {children}
        {shown && shownKey && (
          <aside ref={measureDock} className="study conversation" aria-label={shown.title}>
            <Tutor
              key={shownKey}
              {...shown}
              thread={threads.get(shownKey) ?? { entries: [] }}
              update={(change) => update(shownKey, change)}
              canvas={canvas}
              voice={{
                call: voice,
                live: call?.key === shownKey,
                start: (assisted, attempts) => startCall(shown, { assisted, attempts }),
                open: () => {
                  setCall({ key: shownKey, scope: shown });
                  voice.open();
                },
              }}
            />
          </aside>
        )}
        {(active ?? call?.scope) && (
          <CanvasViewer cid={(active ?? call?.scope)!.cid} canvas={canvas} />
        )}
      </div>
    </Dock.Provider>
  );
}

// Re-registers only when the scope's data changes; callbacks always reach the latest props.
export function Conversation(props: Scope) {
  const show = useContext(Dock);
  const latest = useRef(props);
  useLayoutEffect(() => {
    latest.current = props;
  });
  const hasAssisted = !!props.onAssisted,
    hasBusy = !!props.onBusy;
  const data = JSON.stringify(props);
  useLayoutEffect(() => {
    show?.({
      ...latest.current,
      go: (...a) => latest.current.go?.(...a),
      onAssisted: hasAssisted ? (...a) => latest.current.onAssisted?.(...a) : undefined,
      onBusy: hasBusy ? (...a) => latest.current.onBusy?.(...a) : undefined,
    });
    return () => show?.(null);
  }, [show, data, hasAssisted, hasBusy]);
  return null;
}
