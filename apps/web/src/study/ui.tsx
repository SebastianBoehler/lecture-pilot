import { useI18n } from "../i18n/i18n";
import { PollTimeoutError } from "../shared/polling";
export function useCopy() {
  const { locale } = useI18n();
  return (en: string, de: string) => (locale === "de" ? de : en);
}
/** The machine grade is held back until the learner's own mark (`short` fits a cell). */
export function Withheld({ short }: { short?: boolean }) {
  const c = useCopy();
  return (
    <span role="status">
      {short
        ? c("Awaiting your mark", "Wartet auf deine Bewertung")
        : c(
            "The grade appears after you mark your answer.",
            "Die Bewertung erscheint, nachdem du deine Antwort bewertet hast.",
          )}
    </span>
  );
}
export function Problem({ error, retry }: { error?: Error | null; retry?: () => unknown }) {
  const c = useCopy();
  if (!error) return null;
  return (
    <p className="form-error" role="alert">
      {error instanceof PollTimeoutError
        ? c("Still waiting. Check again.", "Zeitlimit erreicht. Erneut prüfen.")
        : error.message === "HTTP"
          ? c("Request failed.", "Anfrage fehlgeschlagen.")
          : error.message}{" "}
      {retry && (
        <button className="secondary-button" onClick={() => retry()}>
          {c("Try again", "Erneut versuchen")}
        </button>
      )}
    </p>
  );
}
export function Loading({ query }: { query: { error: Error | null; refetch: () => unknown } }) {
  const { t } = useI18n();
  return query.error ? (
    <Problem error={query.error} retry={query.refetch} />
  ) : (
    <p role="status">{t("app.loadingView")}</p>
  );
}
export const percent = (w: number) =>
  new Intl.NumberFormat(document.documentElement.lang || "en", {
    style: "percent",
    maximumFractionDigits: 1,
  }).format(w);
