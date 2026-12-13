import { ArrowRight } from "lucide-react";
import { materialName } from "../../courses/materialName";
import { useCopy } from "../ui";
import type { CanvasCommand } from "../voice/voiceTypes";
import type { CanvasControl, ViewEntry, ViewStatus } from "./useCanvasCommands";

type Copy = ReturnType<typeof useCopy>;
export function viewLabel(command: CanvasCommand, c: Copy) {
  switch (command.type) {
    case "focus":
      return c(`Go to ${command.payload.title}`, `Zu ${command.payload.title}`);
    case "highlight":
      return c(
        `Show passage in ${command.payload.title}`,
        `Textstelle in ${command.payload.title} zeigen`,
      );
    case "open_page": {
      const source = materialName(command.payload.path, 0, c("Source", "Quelle"));
      return c(
        `${source}, page ${command.payload.page}`,
        `${source}, Seite ${command.payload.page}`,
      );
    }
    case "show_plot": {
      const title = command.payload.title ?? `f(x) = ${command.payload.expression}`;
      return c(`Show plot ${title}`, `Graph ${title} anzeigen`);
    }
    case "open_lesson":
      return c(`Open lesson ${command.payload.title}`, `Lektion ${command.payload.title} öffnen`);
  }
}

export function statusNote(status: ViewStatus, c: Copy) {
  switch (status) {
    case "paused":
      return c("View paused", "Ansicht pausiert");
    case "unavailable":
      return c("View unavailable", "Ansicht nicht verfügbar");
    case "failed":
      return c("Could not display this view.", "Diese Ansicht konnte nicht angezeigt werden.");
    case "ack_failed":
      return c("View confirmation failed.", "Anzeige konnte nicht bestätigt werden.");
    default:
      return null;
  }
}

export function ViewChip({ view, canvas }: { view: ViewEntry; canvas: CanvasControl }) {
  const c = useCopy();
  const note = statusNote(view.status, c);
  return (
    <button className="view-chip" onClick={() => canvas.revisit(view.command)}>
      <span>{viewLabel(view.command, c)}</span>
      <ArrowRight size={16} aria-hidden="true" />
      {note && <small>{note}</small>}
    </button>
  );
}

export function FollowControl({ canvas }: { canvas: CanvasControl }) {
  const c = useCopy();
  if (!canvas.views.length) return null;
  return canvas.following ? (
    <button className="secondary-button" onClick={canvas.pause}>
      {c("Pause following", "Folgen pausieren")}
    </button>
  ) : (
    <button className="secondary-button" onClick={canvas.resume}>
      {c("Resume following", "Weiter folgen")}
    </button>
  );
}
