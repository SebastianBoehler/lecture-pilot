import {
  createContext,
  useContext,
  useLayoutEffect,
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

export function Conversation(props: Scope) {
  const show = useContext(Dock);
  useLayoutEffect(() => {
    show?.(props);
    return () => show?.(null);
  }, [show, props]);
  return null;
}
