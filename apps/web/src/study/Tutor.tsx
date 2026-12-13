import { materialName } from "../courses/materialName";
import { useEffect, useRef, useState } from "react";
import { TutorComposer } from "../lesson/TutorComposer";
import { useI18n } from "../i18n/i18n";
import { Text } from "./AnswerEditor";
import { useCopy } from "./ui";
import { AttemptConsentRequired, stream, type Reply, type TutorScope } from "./tutorStream";
import type { Anchor } from "./types";

export function Sources({ sources }: { sources: Anchor[] }) {
  const c = useCopy();
  if (!sources.length) return null;
  return (
    <details>
      <summary>
        {c("Sources", "Quellen")} ({sources.length})
      </summary>
      {sources.map((s, i) => (
        <div key={i}>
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
export function Consent({ accept, tutor = false }: { accept: () => void; tutor?: boolean }) {
  const c = useCopy();
  return (
    <div className="row">
      <span>
        {c(
          "Help before you commit counts as assisted practice. You cannot earn independent credit.",
          "Hilfe vor der Abgabe zählt als unterstützte Übung. Du erhältst keinen Nachweis für selbstständiges Lösen.",
        )}
      </span>
      <button onClick={accept}>
        {tutor
          ? c("Open assisted tutor", "Tutor mit Hilfe öffnen")
          : c("Continue with assistance", "Mit Hilfe fortfahren")}
      </button>
    </div>
  );
}
export function Tutor({
  cid,
  scope,
  assisted = false,
  disabled = false,
  showSources = true,
  onAssisted,
  onBusy,
}: {
  cid: string;
  scope: TutorScope;
  assisted?: boolean;
  showSources?: boolean;
  disabled?: boolean;
  onAssisted?: () => void;
  onBusy?: (busy: boolean) => void;
}) {
  const { t } = useI18n();
  const [needsConsent, setNeedsConsent] = useState(false);
  const [accepted, setAccepted] = useState(false);
  const [turns, setTurns] = useState<{ question: string; reply: Reply }[]>([]);
  const [live, setLive] = useState("");
  const controller = useRef<AbortController | null>(null);
  useEffect(() => () => controller.current?.abort(), []);
  async function send(message: string) {
    const abort = new AbortController();
    controller.current = abort;
    onBusy?.(true);
    try {
      const reply = await stream(
        cid,
        {
          message,
          ...scope,
          history_id: turns.at(-1)?.reply.history_id,
          assisted: assisted || (needsConsent && accepted) || undefined,
        },
        abort.signal,
        setLive,
        t("chat.failed"),
      );
      setTurns([...turns, { question: message, reply }]);
      if (assisted) onAssisted?.();
    } catch (error) {
      if (error instanceof AttemptConsentRequired) setNeedsConsent(true);
      throw error;
    } finally {
      setLive("");
      onBusy?.(false);
    }
  }
  return (
    <details className="line">
      <summary>{t("chat.title")}</summary>
      {assisted && !accepted ? (
        <Consent tutor accept={() => setAccepted(true)} />
      ) : (
        <>
          {turns.map(({ question, reply }, i) => (
            <div key={i}>
              <strong>{question}</strong>
              <Text text={reply.message} />
              {showSources && <Sources sources={reply.citations ?? []} />}
            </div>
          ))}
          {live && (
            <div role="status">
              <Text text={live} />
            </div>
          )}
          {needsConsent && !accepted && <Consent tutor accept={() => setAccepted(true)} />}
          <TutorComposer pending={disabled || (needsConsent && !accepted)} onSendMessage={send} />
        </>
      )}
    </details>
  );
}
