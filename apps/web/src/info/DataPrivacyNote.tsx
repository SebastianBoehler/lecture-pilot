import { useI18n } from "../i18n/i18n";

/** The single local-first data note: what stays on this machine and what reaches the provider. */
export function DataPrivacyNote() {
  const { t } = useI18n();
  return (
    <main className="course-screen privacy-note">
      <h1>{t("privacy.title")}</h1>
      <p>{t("privacy.local")}</p>
      <p>{t("privacy.provider")}</p>
      <p>{t("privacy.control")}</p>
    </main>
  );
}
