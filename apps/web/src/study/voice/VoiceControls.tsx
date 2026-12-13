// The call's controls in the dock. Expanded: status, meter, talk, Stop reply, End, Use text.
// Compact (dock collapsed during a call): status, meter, the last two captions, talk, End.
// Only one instance is mounted at a time, so Space has exactly one owner.
import { useEffect, useLayoutEffect, useRef, type PointerEvent } from "react";
import { useCopy } from "../ui";
import { isLive } from "./voiceReducer";
import type { VoiceCall } from "./useVoiceCall";
import { usePushToTalkKeys, type Owner } from "./usePushToTalkKeys";
import { Meter, statusText, talkLabel } from "./VoiceStatus";

export function VoiceControls({
  voice,
  onRetry,
  onUseText,
  compact = false,
}: {
  voice: VoiceCall;
  onRetry: () => void;
  onUseText: () => void;
  compact?: boolean;
}) {
  const c = useCopy();
  const { state, press, release, discard, stop, end } = voice;
  const owner = useRef<Owner>(null);
  const live = isLive(state.phase);
  const calls = useRef({ press: () => press(), release, discard });
  useLayoutEffect(() => {
    calls.current = { press: () => press(), release, discard };
    if (state.phase !== "talking") owner.current = null;
  });
  usePushToTalkKeys(state.phase, owner, calls);

  const pointerDown = (event: PointerEvent<HTMLButtonElement>) => {
    if (event.button !== 0 || !event.isPrimary || owner.current) return;
    event.currentTarget.setPointerCapture?.(event.pointerId);
    owner.current = "pointer";
    press();
  };
  const pointerUp = () => owner.current === "pointer" && release();
  const pointerLost = () => owner.current === "pointer" && discard();
  const lastTwo = compact ? state.captions.filter((cap) => cap.text).slice(-2) : [];

  return (
    <div className={"voice-controls" + (compact ? " compact" : "")}>
      <p role="status" className="voice-status">
        {statusText(state, c)}
      </p>
      {(live || state.phase === "ended") && <Meter voice={voice} />}
      {lastTwo.map((cap) => (
        <p key={cap.itemId} className="caption">
          <strong>{cap.role === "user" ? c("You", "Du") : c("Tutor", "Tutor")}:</strong> {cap.text}
        </p>
      ))}
      {live && (
        <>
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
            {!compact && state.phase === "speaking" && (
              <button onClick={stop}>{c("Stop reply", "Antwort stoppen")}</button>
            )}
            <button className="secondary-button" onClick={() => end()}>
              {c("End", "Beenden")}
            </button>
            {!compact && (
              <button className="secondary-button" onClick={onUseText}>
                {c("Use text", "Zum Textchat")}
              </button>
            )}
          </div>
          {!compact && <small>{c("Hold Space to talk", "Leertaste zum Sprechen halten")}</small>}
        </>
      )}
      {state.phase === "connecting" && (
        <button onClick={voice.cancel}>{c("Cancel", "Abbrechen")}</button>
      )}
      {!compact && (state.phase === "error" || state.phase === "ended") && (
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
