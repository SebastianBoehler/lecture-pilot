import { useState } from "react";
import { useI18n } from "../i18n/i18n";

/** One-tap first questions for the tutor (the server picks the teaching move from evidence). */
export function TutorStarters({
  starters,
  hidden,
  disabled,
  ask,
}: {
  starters: string[];
  hidden: boolean;
  disabled: boolean;
  ask: (message: string) => Promise<unknown>;
}) {
  const { t } = useI18n();
  const [error, setError] = useState("");
  if (!starters.length && !error) return null;
  return (
    <div className="tutor-starters" hidden={hidden}>
      {starters.map((starter) => (
        <button
          key={starter}
          disabled={disabled}
          onClick={() => {
            setError("");
            ask(starter).catch((cause: unknown) =>
              setError(cause instanceof Error ? cause.message : t("chat.failed")),
            );
          }}
        >
          {starter}
        </button>
      ))}
      {error && (
        <p className="form-error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
