import { useEffect, useLayoutEffect, useRef, type PointerEvent } from "react";
import { useI18n } from "../../i18n/i18n";
import { useCopy } from "../ui";
import { elapsed, isLive, warning, type VoiceState } from "./voiceReducer";
import type { VoiceCall } from "./useVoiceCall";

type Copy = ReturnType<typeof useCopy>;
const BLOCKED_TARGET =
  "input, textarea, select, button, a, summary, label, dialog, [contenteditable], [role=slider], " +
  "[role=dialog], [role=textbox], .canvas-viewer, figure, canvas, svg";

export function statusText(state: VoiceState, c: Copy): string {
  const p = state.problem;
  switch (state.phase) {
    case "idle":
      return c("Tutor", "Tutor");
    case "consent":
      return c("Start voice?", "Sprachmodus starten?");
    case "connecting":
      return c("Connecting…", "Verbindung wird hergestellt…");
    case "ready":
      return c("Ready · Mic off", "Bereit · Mikro aus");
    case "talking":
      return c("Mic on", "Mikro an");
    case "thinking":
      return c("Thinking…", "Tutor denkt nach…");
    case "speaking":
      return c("Tutor speaking", "Tutor spricht");
    case "interrupted":
      return c("Interrupted", "Unterbrochen");
    case "blocked":
      return p === "exam"
        ? c("Voice is off during exams and open mocks.", "Bei Prüfungen und laufenden Probeprüfungen ist der Sprachmodus gesperrt.") // prettier-ignore
        : c("Voice unavailable for this activity.", "Sprachmodus bei dieser Aktivität nicht verfügbar.") // prettier-ignore
    case "ended":
      if (p === "time_limit") return c("30-minute limit reached.", "30-Minuten-Limit erreicht.");
      if (p === "silence")
        return c("Call ended after 3 minutes of silence.", "Gespräch nach 3 Minuten Stille beendet.") // prettier-ignore
      return c("Call ended", "Gespräch beendet");
    case "error":
      if (p === "key")
        return c("OpenAI key missing. Add it on the server.", "OpenAI-Schlüssel fehlt. Hinterlege ihn auf dem Server.") // prettier-ignore
      if (p === "mic_denied")
        return c("Allow microphone access in your browser.", "Erlaube im Browser den Mikrofonzugriff.") // prettier-ignore
      if (p === "no_mic") return c("No microphone found.", "Kein Mikrofon gefunden.");
      if (p === "hangup_unconfirmed")
        return c("Could not confirm hang-up.", "Gesprächsende konnte nicht bestätigt werden.");
      if (p === "lost")
        return c("Connection lost. Voice stopped.", "Verbindung verloren. Sprachmodus beendet.");
      return state.detail ?? c("Connection lost. Voice stopped.", "Verbindung verloren. Sprachmodus beendet."); // prettier-ignore
  }
}

function talkLabel(state: VoiceState, c: Copy) {
  if (state.phase === "talking")
    return state.latched
      ? c("Send turn", "Beitrag senden")
      : c("Release to send", "Zum Senden loslassen");
  if (state.phase === "thinking" || state.phase === "speaking")
    return c("Hold to interrupt", "Zum Unterbrechen halten");
  return c("Hold to talk", "Zum Sprechen halten");
}

const clock = (seconds: number) =>
  `${String(Math.floor(seconds / 60)).padStart(2, "0")}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

function Meter({ voice }: { voice: VoiceCall }) {
  const c = useCopy();
  const { locale } = useI18n();
  const { state, now } = voice;
  const live = isLive(state.phase);
  const seconds = live ? elapsed(state, now) : (state.clock?.elapsed ?? 0);
  const money = new Intl.NumberFormat(locale, { style: "currency", currency: "USD" });
  const note = live ? warning(state, now) : null;
  return (
    <>
      <div className="voice-meter">
        <span>{c("Practice only", "Nur zum Üben")}</span>
        <span aria-label={c("Elapsed time", "Gesprächsdauer")}>{clock(seconds)} / 30:00</span>
        <span>
          {state.cost === null
            ? c("Cost unknown", "Kosten unbekannt")
            : c(`Est. ${money.format(state.cost)}`, `Geschätzt ${money.format(state.cost)}`)}
        </span>
      </div>
      {note && (
        <small role="status">
          {note === "minute"
            ? c("1 minute left", "Noch 1 Minute")
            : c(
                "Speak within 30 seconds to stay connected.",
                "Sprich innerhalb von 30 Sekunden, damit die Verbindung bestehen bleibt.",
              )}
        </small>
      )}
    </>
  );
}

export function VoiceControls({
  voice,
  onRetry,
  onUseText,
}: {
  voice: VoiceCall;
  onRetry: () => void;
  onUseText: () => void;
}) {
  const c = useCopy();
  const { state, press, release, discard, stop, end } = voice;
  const owner = useRef<"pointer" | "space" | "latch" | null>(null);
  const live = isLive(state.phase);
  const calls = useRef({ press, release, discard });
  useLayoutEffect(() => {
    calls.current = { press, release, discard };
    if (state.phase !== "talking") owner.current = null;
  });

  useEffect(() => {
    if (!live) return;
    const down = (event: KeyboardEvent) => {
      if (event.key === "Escape" && owner.current) return calls.current.discard();
      if (event.key !== " " || event.repeat || event.isComposing) return;
      if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey || owner.current) return;
      const target = event.target as HTMLElement | null;
      const talk = target?.classList.contains("voice-talk");
      if (!talk && target?.closest(BLOCKED_TARGET)) return;
      if (!talk && !target?.closest("main, .study, body")) return;
      const selection = document.getSelection();
      if (selection && !selection.isCollapsed) return;
      event.preventDefault();
      owner.current = "space";
      calls.current.press();
    };
    const up = (event: KeyboardEvent) => {
      if (event.key !== " " || owner.current !== "space") return;
      event.preventDefault();
      calls.current.release();
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
    };
  }, [live]);

  const pointerDown = (event: PointerEvent<HTMLButtonElement>) => {
    if (event.button !== 0 || !event.isPrimary || owner.current) return;
    event.currentTarget.setPointerCapture?.(event.pointerId);
    owner.current = "pointer";
    press();
  };
  const pointerUp = () => owner.current === "pointer" && release();
  const pointerLost = () => owner.current === "pointer" && discard();

  return (
    <div className="voice-controls">
      <p role="status" className="voice-status">
        {statusText(state, c)}
      </p>
      {(live || state.phase === "ended") && <Meter voice={voice} />}
      {live && (
        <>
          {state.mode === "listen" && (
            <p className="voice-listen">
              <strong>{c("Listen only", "Nur zuhören")}</strong>{" "}
              {c(
                "The tutor can listen and ask questions.",
                "Der Tutor kann zuhören und Fragen stellen.",
              )}
            </p>
          )}
          <div className="row">
            <button
              className="primary-button voice-talk"
              aria-pressed={state.phase === "talking"}
              onPointerDown={pointerDown}
              onPointerUp={pointerUp}
              onPointerCancel={pointerLost}
              onLostPointerCapture={pointerLost}
              onContextMenu={(event) => event.preventDefault()}
              onClick={(event) => {
                if (event.detail !== 0 || owner.current === "pointer") return; // pointer holds
                if (owner.current === "latch") return release();
                if (owner.current) return;
                owner.current = "latch";
                press(true);
              }}
            >
              {talkLabel(state, c)}
            </button>
            {state.phase === "speaking" && (
              <button onClick={stop}>{c("Stop reply", "Antwort stoppen")}</button>
            )}
            <button className="secondary-button" onClick={() => end()}>
              {c("End", "Beenden")}
            </button>
            <button className="secondary-button" onClick={onUseText}>
              {c("Use text", "Zum Textchat")}
            </button>
          </div>
          <small>{c("Hold Space to talk", "Leertaste zum Sprechen halten")}</small>
        </>
      )}
      {state.phase === "connecting" && (
        <button onClick={voice.cancel}>{c("Cancel", "Abbrechen")}</button>
      )}
      {(state.phase === "error" || state.phase === "ended") && (
        <div className="row">
          <button onClick={onRetry} hidden={state.problem === "consent"}>
            {state.phase === "ended"
              ? c("Start again", "Neu starten")
              : c("Retry", "Erneut versuchen")}
          </button>
          <button className="secondary-button" onClick={onUseText}>
            {c("Use text", "Zum Textchat")}
          </button>
        </div>
      )}
    </div>
  );
}

export const DISCLOSURE_VERSION = "1";
export function VoiceConsent({ accept, cancel }: { accept: () => void; cancel: () => void }) {
  const c = useCopy();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => heading.current?.focus(), []);
  return (
    <section className="voice-consent" aria-labelledby="voice-consent-title">
      <h3 id="voice-consent-title" tabIndex={-1} ref={heading}>
        {c("Start voice?", "Sprachmodus starten?")}
      </h3>
      <p>
        {c(
          "Your audio goes to OpenAI. Captions from both sides join this chat. Voice practice does not count toward mastery. Calls end after 30 minutes or 3 minutes of silence.",
          "Dein Ton wird an OpenAI übertragen. Die Untertitel beider Seiten erscheinen in diesem Chat. Sprachübungen zählen nicht als Lernnachweis. Das Gespräch endet nach 30 Minuten oder 3 Minuten Stille.",
        )}
      </p>
      <div className="row">
        <button className="primary-button" onClick={accept}>
          {c("Start voice", "Sprachmodus starten")}
        </button>
        <button onClick={cancel}>{c("Cancel", "Abbrechen")}</button>
      </div>
    </section>
  );
}
