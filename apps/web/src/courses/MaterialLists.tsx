import { Trash2 } from "lucide-react";

import { useI18n } from "../i18n/i18n";
import type { CourseMaterialFile } from "../shared/courseApi";
import { formatBytes } from "./materialUpload";
import type { UploadItem } from "./useCourseMaterials";

/** Per-file outcome of the latest upload, including local and server rejections. */
export function UploadResultList({ items }: { items: UploadItem[] }) {
  const { t } = useI18n();
  if (!items.length) return null;
  return (
    <section className="material-section" aria-labelledby="upload-results-heading">
      <h2 id="upload-results-heading">{t("materials.results")}</h2>
      <ul className="material-list">
        {items.map((item, index) => (
          <li className={`material-row is-${item.status}`} key={index}>
            <span className="material-path" title={item.path}>
              {item.path}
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
    </section>
  );
}

/** The course's stored files with their processing state; each can be deleted. */
export function MaterialFileList({
  files,
  onDelete,
}: {
  files: CourseMaterialFile[];
  onDelete: (path: string) => void;
}) {
  const { t } = useI18n();
  return (
    <section className="material-section" aria-labelledby="material-files-heading">
      <h2 id="material-files-heading">{t("materials.files")}</h2>
      {files.length ? (
        <ul className="material-list">
          {files.map((file) => (
            <li className={`material-row is-${file.status}`} key={file.path}>
              <span className="material-path" title={file.path}>
                {file.path}
              </span>
              <span className="material-meta">
                {file.kind} · {formatBytes(file.size_bytes)}
              </span>
              <span className={`material-status is-${file.status}`}>
                {t(`materials.status.${file.status}`)}
              </span>
              {file.error ? <span className="material-error">{file.error}</span> : null}
              <button
                aria-label={t("materials.delete", { path: file.path })}
                className="icon-action"
                type="button"
                onClick={() => {
                  if (window.confirm(t("materials.deleteConfirm", { path: file.path }))) {
                    onDelete(file.path);
                  }
                }}
              >
                <Trash2 aria-hidden="true" size={15} />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="material-empty">{t("materials.noFiles")}</p>
      )}
    </section>
  );
}
