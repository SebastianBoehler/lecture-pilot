// Register only mounted, visible material. A missing target must never trigger navigation.
type Target = "block" | "lesson" | "item" | "source";
const targets = new Map<string, HTMLElement>();
export function registerTarget(type: Target, id: string) {
  const key = type + ":" + id;
  return (element: HTMLElement | null) => {
    if (!element) return;
    targets.set(key, element);
    return () => {
      if (targets.get(key) === element) targets.delete(key);
    };
  };
}

/** A mounted target without focusing or scrolling it (canvas commands never take focus). */
export function findTarget(type: Target, id: string): HTMLElement | null {
  const target = targets.get(type + ":" + id);
  return target?.isConnected ? target : null;
}

export function focusTarget(type: Target, id: string, section?: number) {
  const target = targets.get(type + ":" + id);
  const element =
    section === undefined ? target : target?.querySelectorAll<HTMLElement>(".reading h2")[section];
  if (!element?.isConnected) return false;
  element.tabIndex = -1;
  element.focus({ preventScroll: true });
  element.scrollIntoView({ block: "start" });
  return true;
}
