import {
  createContext,
  useContext,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
  type ComponentProps,
} from "react";
import { Tutor } from "./Tutor";
import type { Reply } from "./tutorStream";
import "./session.css";

type Scope = Omit<ComponentProps<typeof Tutor>, "history" | "remember">;
type History = { question: string; reply: Reply }[];
const Dock = createContext<((scope: Scope | null) => void) | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [active, setActive] = useState<Scope | null>(null);
  const [history] = useState(() => new Map<string, History>());
  const key = active && JSON.stringify([active.cid, active.scope]);
  return (
    <Dock.Provider value={setActive}>
      <div className={active ? "session-layout" : "session-idle"}>
        {children}
        {active && key && (
          <aside className="study conversation" aria-label={active.title}>
            <Tutor
              key={key}
              {...active}
              history={history.get(key)}
              remember={(turns) => history.set(key, turns)}
            />
          </aside>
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
      onAssisted: hasAssisted ? (...a) => latest.current.onAssisted?.(...a) : undefined,
      onBusy: hasBusy ? (...a) => latest.current.onBusy?.(...a) : undefined,
    });
    return () => show?.(null);
  }, [show, data, hasAssisted, hasBusy]);
  return null;
}
