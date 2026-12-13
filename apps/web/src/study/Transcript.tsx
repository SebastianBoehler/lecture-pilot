// One chronological conversation for text and voice: typed turns with citations, voice
// captions (finals once, interrupted marked), and a chip for every canvas command.
import { useLayoutEffect, useRef, useState } from "react";
import { Text } from "./AnswerEditor";
import { useCopy } from "./ui";
import type { Reply } from "./tutorStream";
import type { Caption } from "./voice/voiceReducer";
import type { CanvasControl } from "./view/useCanvasCommands";
import { ViewChip } from "./view/ViewChips";

export type Entry =
  | { kind: "text"; question: string; reply: Reply; at: number }
  | ({ kind: "voice"; call: string; at: number } & Caption);
export type Thread = { entries: Entry[]; historyId?: string; draft?: string };
type Row =
  Entry | ({ kind: "live"; at: number } & Caption) | { kind: "view"; at: number; index: number };

export function Transcript({
  entries,
  live,
  canvas,
  renderSources,
}: {
  entries: Entry[];
  live: Caption[];
  canvas: CanvasControl;
  renderSources: (reply: Reply) => React.ReactNode;
}) {
  const c = useCopy();
  const box = useRef<HTMLDivElement>(null);
  const [behind, setBehind] = useState(false);
  const rows: Row[] = [
    ...entries,
    ...live.map((caption) => ({ ...caption, kind: "live" as const })),
    ...canvas.views.map((view, index) => ({ kind: "view" as const, at: view.at, index })),
  ].sort((a, b) =>
    "order" in a && "order" in b && a.at === b.at ? a.order - b.order : a.at - b.at,
  );
  const atEnd = useRef(true);
  const count = rows.length + live.map((l) => l.text).join("").length;
  useLayoutEffect(() => {
    const element = box.current;
    if (!element) return;
    if (atEnd.current)
      element.scrollTop = element.scrollHeight; // follow only from the tail
    else setBehind(true);
  }, [count]);
  const speaker = (role: string) => (role === "user" ? c("You", "Du") : c("Tutor", "Tutor"));
  return (
    <>
      <div
        ref={box}
        className="transcript"
        onScroll={(event) => {
          const el = event.currentTarget;
          atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight <= 24;
          if (atEnd.current) setBehind(false);
        }}
      >
        {rows.map((row) => {
          if (row.kind === "text")
            return (
              <div key={"t" + row.at}>
                <strong>{row.question}</strong>
                <Text text={row.reply.message} />
                {renderSources(row.reply)}
              </div>
            );
          if (row.kind === "view") {
            const view = canvas.views[row.index];
            return <ViewChip key={view.command.id} view={view} canvas={canvas} />;
          }
          return (
            <p
              key={row.itemId}
              className={"caption" + (row.kind === "live" && !row.final ? " provisional" : "")}
            >
              <strong>{speaker(row.role)}: </strong>
              {row.interrupted ? (
                <em>{c("Interrupted", "Unterbrochen")}</em>
              ) : row.unavailable ? (
                <em>{c("Caption unavailable", "Untertitel nicht verfügbar")}</em>
              ) : (
                row.text
              )}
            </p>
          );
        })}
      </div>
      {behind && (
        <button
          className="secondary-button"
          onClick={() => {
            box.current?.scrollTo({ top: box.current.scrollHeight });
            setBehind(false);
          }}
        >
          {c("Latest", "Zum Ende")}
        </button>
      )}
      <div className="visually-hidden" aria-live="polite" aria-atomic="true">
        {live
          .filter((l) => l.final)
          .slice(-1)
          .map(
            (l) =>
              `${speaker(l.role)}: ${l.interrupted ? c("Interrupted", "Unterbrochen") : l.text}`,
          )}
      </div>
    </>
  );
}
