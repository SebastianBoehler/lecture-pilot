import { useCopy } from "../study/ui";
import { materialName } from "./materialName";

import { useI18n } from "../i18n/i18n";

import { formatBytes } from "./materialUpload";
import type { UploadItem } from "./useCourseMaterials";

/** Per-file outcome of the latest upload, including local and server rejections. */
export function UploadResultList({ items }: { items: UploadItem[] }) {
  const { t, locale } = useI18n();
  const c = useCopy();
  const rejected = items.filter((x) => x.status === "rejected").length;
  const uploaded = items.filter((x) => x.status === "uploaded").length;
  const other = items.length - uploaded - rejected;
  if (!items.length) return null;
  return (
    <section className="material-section" aria-labelledby="upload-results-heading">
      <h2 id="upload-results-heading">{t("materials.results")}</h2>
      <p role="status">
        {uploaded} {c("uploaded", "hochgeladen")}
        {other > 0 && " · " + other + " " + c("unchanged or ignored", "unverändert oder ignoriert")}
        {rejected > 0 &&
          " · " +
            rejected +
            " " +
            c(
              "rejected. Select these files again to retry.",
              "abgelehnt. Wähle diese Dateien erneut aus.",
            )}
      </p>
      <details open={rejected > 0}>
        <summary>{c("Show upload details", "Details zum Hochladen")}</summary>
        <ul className="material-list">
          {items.map((item, index) => (
            <li className={`material-row is-${item.status}`} key={index}>
              <span
                className="material-path"
                title={materialName(item.path, index, locale === "de" ? "Datei" : "File")}
              >
                {materialName(item.path, index, locale === "de" ? "Datei" : "File")}
              </span>
              <span className="material-meta">{formatBytes(item.size)}</span>
              <span className={`material-status is-${item.status}`}>
                {t(`materials.status.${item.status}`)}
              </span>
              {item.status === "rejected" ? (
                <span className="material-error">
                  {item.reason
                    ? t(`materials.rejection.${item.reason}`, {
                        limit: item.maxBytes ? formatBytes(item.maxBytes) : "",
                      })
                    : item.error}
                </span>
              ) : null}
            </li>
          ))}
        </ul>
      </details>
    </section>
  );
}
