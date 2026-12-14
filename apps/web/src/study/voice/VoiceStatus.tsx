// Status copy (VOICE-UI-SPEC "Call states and exact copy") and the call meter.
import { useI18n } from "../../i18n/i18n";
import { useCopy } from "../ui";
import { elapsed, isLive, warning, type VoiceState } from "./voiceReducer";
import type { VoiceCall } from "./useVoiceCall";

export type Copy = ReturnType<typeof useCopy>;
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
      if (p === "answer_committed")
        return c("Voice is paused until you see the solution of your answer.", "Der Sprachmodus pausiert, bis du die Lösung zu deiner Antwort gesehen hast.") // prettier-ignore
      return p === "exam"
        ? c("Voice is off during exams and open mocks.", "Bei Prüfungen und laufenden Probeprüfungen ist der Sprachmodus gesperrt.") // prettier-ignore
        : c("Voice unavailable for this activity.", "Sprachmodus bei dieser Aktivität nicht verfügbar.") // prettier-ignore
    case "ended":
      if (p === "time_limit") return c("30-minute limit reached.", "30-Minuten-Limit erreicht.");
      if (p === "silence")
        return c("Call ended after 3 minutes of silence.", "Gespräch nach 3 Minuten Stille beendet."); // prettier-ignore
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

const QUOTA = new Set([
  "insufficient_quota",
  "credit_balance_exhausted",
  "billing_hard_limit_reached",
]);
export function noticeText(code: string, c: Copy) {
  if (QUOTA.has(code))
    return c("OpenAI credits are exhausted. Add credits, then try again.", "Das OpenAI-Guthaben ist aufgebraucht. Lade es auf und versuche es dann erneut."); // prettier-ignore
  if (code === "rate_limit_exceeded")
    return c("Too many requests. Wait a minute, then talk again.", "Zu viele Anfragen. Warte eine Minute und sprich dann erneut."); // prettier-ignore
  return c("The tutor could not answer. Talk again.", "Der Tutor konnte nicht antworten. Sprich erneut."); // prettier-ignore
}

export function talkLabel(state: VoiceState, c: Copy) {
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

export function Meter({ voice }: { voice: VoiceCall }) {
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
