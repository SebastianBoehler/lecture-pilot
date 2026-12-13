import { useCopy } from "../study/ui";
import type { Go } from "../shell/appRoute";
import { useI18n } from "../i18n/i18n";

/** The single local-first data note: what stays on this machine and what reaches the provider. */
export function DataPrivacyNote({ go }: { go: Go }) {
  const { t } = useI18n();
  const c = useCopy();
  return (
    <main className="course-screen privacy-note study">
      <h1>{t("privacy.title")}</h1>
      <section>
        <h2>{c("On this device", "Auf diesem Gerät")}</h2>
        <p>{t("privacy.local")}</p>
      </section>
      <section className="line">
        <h2>{c("What the model provider receives", "Was der Modellanbieter erhält")}</h2>
        <p>{t("privacy.provider")}</p>
      </section>
      <section className="line">
        <h2>{c("Review or delete data", "Daten prüfen oder löschen")}</h2>
        <p>{t("privacy.control")}</p>
        <div className="row">
          <button onClick={() => go({ view: "profile" })}>
            {c("Review tutor memory", "Tutor-Gedächtnis prüfen")}
          </button>
          <button onClick={() => go({ view: "courses" })}>{t("courses.title")}</button>
        </div>
      </section>
    </main>
  );
}
