import { useI18n } from "../i18n/i18n";
import { PollTimeoutError } from "../shared/polling";
export function useCopy() {
  const { locale } = useI18n();
  return (en: string, de: string) => (locale === "de" ? de : en);
}
export function Withheld() {
  const c = useCopy();
  return <span role="status">{c("Grade withheld", "Bewertung ausgeblendet")}</span>;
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
