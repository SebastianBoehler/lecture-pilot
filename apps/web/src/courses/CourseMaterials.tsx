import { formatBytes } from "./materialUpload";
import { IngestionPanel } from "../study/IngestionPanel";
import { useCopy } from "../study/ui";
import { useI18n } from "../i18n/i18n";
import type { Course } from "../shared/types";
import { MaterialDropZone } from "./MaterialDropZone";
import { UploadResultList } from "./MaterialLists";
import { useCourseMaterials } from "./useCourseMaterials";

export function CourseMaterials({
  course,
  onBack,
  refresh,
}: {
  refresh: () => Promise<void>;
  course: Course;
  onBack: () => void;
}) {
  const { t } = useI18n();
  const c = useCopy();
  const state = useCourseMaterials(course.id, refresh);
  const supported = state.materials?.supported_uploads ?? [];
  const limits = new Map<number, string[]>();
  for (const { max_bytes, suffix } of supported) {
    const group = limits.get(max_bytes) ?? [];
    group.push(suffix);
    limits.set(max_bytes, group);
  }
  const done = state.uploads.filter(
    (item) => item.status !== "queued" && item.status !== "uploading",
  ).length;
  return (
    <main className="course-screen materials">
      <header className="course-screen-header">
        <h1>{t("materials.title")}</h1>
        <button className="secondary-button" type="button" onClick={onBack}>
          {t("materials.backToCourse")}
        </button>
      </header>
      {state.error && (
        <p className="form-error" role="alert">
          {state.error}{" "}
          <button className="secondary-button" onClick={() => void state.reload()}>
            {c("Try again", "Erneut versuchen")}
          </button>
        </p>
      )}
      {state.uploading && (
        <p className="material-progress" role="status">
          {t("materials.uploading", { done, total: state.uploads.length })}
        </p>
      )}
      {!state.uploading && <UploadResultList items={state.uploads} />}
      {state.materials ? (
        <IngestionPanel
          cid={course.id}
          uploading={state.uploading}
          stored={state.materials.files}
          remove={(path) => void state.remove(path)}
          reload={state.reload}
          onReady={onBack}
        >
          <div className="material-upload">
            <p>{t("materials.help")}</p>
            <MaterialDropZone
              disabled={state.uploading}
              onFiles={(files) => void state.upload(files)}
            />
            {supported.length > 0 && (
              <details>
                <summary>{c("Supported formats", "Unterstützte Formate")}</summary>
                <dl className="material-formats">
                  {[...limits]
                    .sort(([a], [b]) => a - b)
                    .map(([bytes, types]) => (
                      <div key={bytes}>
                        <dt>
                          {c("Up to", "Bis")} {formatBytes(bytes)}
                        </dt>
                        <dd>{types.join(", ")}</dd>
                      </div>
                    ))}
                </dl>
              </details>
            )}
          </div>
        </IngestionPanel>
      ) : (
        !state.error && <p role="status">{t("materials.loading")}</p>
      )}
    </main>
  );
}
