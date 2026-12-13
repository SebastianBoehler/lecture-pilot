import { LockKeyhole } from "lucide-react";
import { registerTarget } from "./canvasTargets";
import { materialName } from "../courses/materialName";
import { useEffect, useId, useRef, useState } from "react";
import { TutorComposer } from "../lesson/TutorComposer";
import { useI18n } from "../i18n/i18n";
import { Text } from "./AnswerEditor";
import { useCopy } from "./ui";
import { Consent } from "./Consent";
import { AttemptConsentRequired, stream, type TutorScope } from "./tutorStream";
import { Transcript, type Thread } from "./Transcript";
import { TutorStarters } from "./TutorStarters";
import type { CanvasControl } from "./view/useCanvasCommands";
import { FollowControl } from "./view/ViewChips";
import type { VoiceCall } from "./voice/useVoiceCall";
import { isBusy, isLive } from "./voice/voiceReducer";
import { DISCLOSURE_VERSION, VoiceConsent, VoiceControls } from "./voice/VoiceControls";
import type { Anchor } from "./types";

const CONSENT_KEY = "lecturepilot.voiceDisclosure";
const consented = () => {
  try {
    return localStorage.getItem(CONSENT_KEY) === DISCLOSURE_VERSION;
  } catch {
    return false;
  }
};

export function Sources({ sources }: { sources: Anchor[] }) {
  const c = useCopy();
  if (!sources.length) return null;
  return (
    <details>
      <summary>
        {c("Sources", "Quellen")} ({sources.length})
      </summary>
      {sources.map((s, i) => (
        <div ref={registerTarget("source", s.material_digest + ":" + s.page)} key={i}>
          <strong>
            {s.path
              ? materialName(s.path, i, c("Source", "Quelle"))
              : c("Source ", "Quelle ") + (i + 1)}
          </strong>{" "}
          · {c("Page", "Seite")} {s.page}
          {s.page_end ? "–" + s.page_end : ""}
          {s.excerpt && <blockquote>{s.excerpt}</blockquote>}
        </div>
      ))}
    </details>
  );
}
export type TutorVoice = {
  call: VoiceCall;
  live: boolean; // the call belongs to this conversation
  start: (assisted?: boolean, attempts?: string[]) => void; // attempts: course-wide opt-in
  open: () => void; // the first use shows the disclosure
};
export function Tutor({
  cid,
  scope,
  title,
  blocked,
  thread,
  update,
  canvas,
  voice,
  assisted = false,
  disabled = false,
  showSources = true,
  onAssisted,
  onBusy,
  starters,
}: {
  cid: string;
  scope: TutorScope;
  title: string;
  blocked?: string;
  thread: Thread;
  update: (change: (thread: Thread) => Thread) => void;
  canvas: CanvasControl;
  voice: TutorVoice;
  assisted?: boolean; // an issued attempt: help needs explicit consent
  showSources?: boolean;
  disabled?: boolean;
  onAssisted?: () => void;
  onBusy?: (busy: boolean) => void;
  starters?: string[]; // first questions offered while the conversation is empty
}) {
  const { t } = useI18n();
  const c = useCopy();
  const region = useId();
  const [open, setOpen] = useState(false);
  const [needsConsent, setNeedsConsent] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const [live, setLive] = useState("");
  const [sending, setSending] = useState(false);
  const [dictating, setDictating] = useState(false);
  const [wantVoice, setWantVoice] = useState(false); // Voice waits for the assisted consent
  const [textMode, setTextMode] = useState(false); // "Use text" after a call: composer back
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  const call = voice.call;
  const phase = voice.live ? call.state.phase : "idle";
  const calling = isBusy(phase);
  const helpGranted = assisted ? accepted : needsConsent && accepted;
  const requested = useRef(false);
  useEffect(() => {
    if (voice.live && isLive(phase) && requested.current) {
      requested.current = false;
      onAssisted?.(); // the server recorded the help: refetch before showing it
    }
  }, [voice.live, phase, onAssisted]);

  async function send(message: string) {
    const abort = new AbortController();
    controller.current = abort;
    onBusy?.(true);
    setSending(true);
    try {
      const reply = await stream(
        cid,
        {
          message,
          ...scope,
          history_id: thread.historyId,
          assisted: assisted || (needsConsent && accepted) || undefined,
        },
        abort.signal,
        setLive,
        t("chat.failed"),
        (command) => canvas.receive(command),
      );
      update((old) => ({
        historyId: reply.history_id ?? old.historyId,
        entries: [...old.entries, { kind: "text", question: message, reply, at: Date.now() }],
      }));
      if (assisted) onAssisted?.();
    } catch (error) {
      if (error instanceof AttemptConsentRequired) setNeedsConsent(true);
      throw error;
    } finally {
      setLive("");
      setSending(false);
      onBusy?.(false);
    }
  }
  const startVoice = (help = helpGranted, attempts?: string[]) => {
    setOpen(true);
    setTextMode(false);
    requested.current = help;
    voice.start(help || undefined, attempts);
  };
  const beginVoice = (help = helpGranted) => (consented() ? startVoice(help) : voice.open());
  const accept = () => {
    setAccepted(true);
    if (wantVoice) beginVoice(true);
    setWantVoice(false);
  };
  // End (not cancel) keeps the call's captions, so the session saves them to this thread.
  const useText = () => {
    if (calling || phase === "consent") call.end();
    setTextMode(true);
    setOpen(true);
    requestAnimationFrame(() => document.getElementById("tutor-message")?.focus());
  };
  const voiceReason = dictating
    ? c("Finish dictation first.", "Beende zuerst das Diktat.")
    : sending
      ? c("Waiting for the reply…", "Warte auf die Antwort…")
      : null;
  const voiceBlocked = voice.live && phase === "blocked";
  // One-tap first questions, while the conversation is empty and help needs no consent.
  const offered =
    starters && !thread.entries.length && !assisted && !needsConsent && !sending ? starters : [];
  const liveCaptions = voice.live && calling ? call.state.captions : [];
  const controls = voice.live && !textMode && phase !== "idle" && phase !== "consent";
  const draft = {
    initialDraft: thread.draft,
    onDraftChange: (text: string) =>
      update((old) => (old.draft === text ? old : { ...old, draft: text })),
  };
  return (
    <>
      <div
        className={blocked || assisted ? "scope" : "visually-hidden"}
        role={blocked ? "status" : undefined}
      >
        {(blocked || (assisted && !accepted)) && <LockKeyhole size={18} aria-hidden="true" />}
        {blocked ?? (assisted && accepted ? c("Assisted practice", "Unterstützte Übung") : title)}
      </div>
      <div className="row dock-entry" hidden={!!blocked}>
        <button
          disabled={!!blocked}
          aria-expanded={open}
          aria-controls={region}
          aria-label={
            open ? c("Collapse tutor", "Tutor zuklappen") : c("Expand tutor", "Tutor aufklappen")
          }
          onClick={() => setOpen(!open)}
        >
          {t("chat.title")}
        </button>
        <button
          aria-pressed={calling}
          disabled={!!blocked || !!voiceReason || calling || voiceBlocked || disabled}
          aria-describedby={voiceReason ? region + "-voice" : undefined}
          onClick={() => {
            setOpen(true);
            if (assisted && !accepted)
              setWantVoice(true); // consent first, then the call
            else beginVoice();
          }}
        >
          {c("Voice", "Sprachmodus")}
        </button>
        {!canvas.following && <FollowControl canvas={canvas} />}
        {voiceReason && <small id={region + "-voice"}>{voiceReason}</small>}
      </div>
      <TutorStarters
        starters={offered}
        hidden={!!blocked}
        disabled={disabled || sending || calling}
        ask={(starter) => {
          setOpen(true);
          return send(starter);
        }}
      />
      {controls && !open && (
        <VoiceControls compact voice={call} onRetry={() => startVoice()} onUseText={useText} />
      )}
      <div id={region} hidden={!open || !!blocked} className="dock-body">
        {assisted && !accepted && !calling ? <Consent tutor accept={accept} /> : null}
        {voice.live && calling && helpGranted && assisted && (
          <small>{c("Assisted practice", "Unterstützte Übung")}</small>
        )}
        {controls && phase === "error" && call.state.problem === "consent" && (
          <Consent
            tutor
            count={call.state.consentFor?.length}
            accept={() => {
              setNeedsConsent(true);
              setAccepted(true);
              startVoice(true, call.state.consentFor);
            }}
          />
        )}
        {phase !== "blocked" && (
          <Transcript
            entries={thread.entries}
            live={liveCaptions}
            canvas={canvas}
            renderSources={(reply) =>
              showSources ? <Sources sources={reply.citations ?? []} /> : null
            }
          />
        )}
        {canvas.following && <FollowControl canvas={canvas} />}
        {live && (
          <div role="status">
            <Text text={live} />
          </div>
        )}
        {needsConsent && !accepted && <Consent tutor accept={accept} />}
        {voice.live && phase === "consent" ? (
          <VoiceConsent
            accept={() => {
              try {
                localStorage.setItem(CONSENT_KEY, DISCLOSURE_VERSION);
              } catch {
                /* the disclosure shows again next time */
              }
              startVoice();
            }}
            cancel={call.cancel}
          />
        ) : controls ? (
          open && <VoiceControls voice={call} onRetry={() => startVoice()} onUseText={useText} />
        ) : (
          (!assisted || accepted) && (
            <TutorComposer
              pending={disabled || (needsConsent && !accepted)}
              onSendMessage={send}
              onDictation={setDictating}
              {...draft}
            />
          )
        )}
      </div>
    </>
  );
}
