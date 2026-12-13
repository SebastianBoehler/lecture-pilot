import { IngestionPanel } from "../study/IngestionPanel";
import { useI18n } from "../i18n/i18n";
import type { Course } from "../shared/types";
import { MaterialDropZone } from "./MaterialDropZone";
import { MaterialFileList, UploadResultList } from "./MaterialLists";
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
  const state = useCourseMaterials(course.id, refresh);
  const supported = state.materials?.supported_uploads ?? [];
  const done = state.uploads.filter(
    (item) => item.status !== "queued" && item.status !== "uploading",
  ).length;

  return (
    <main className="course-screen">
      <header className="course-screen-header">
        <div>
          <p className="course-eyebrow">{course.title}</p>
          <h1>{t("materials.title")}</h1>
          <p>{t("materials.help")}</p>
        </div>
        <button className="secondary-button" type="button" onClick={onBack}>
          {t("materials.backToCourse")}
        </button>
      </header>
      <MaterialDropZone
        disabled={state.uploading || !state.materials}
        onFiles={(files) => void state.upload(files)}
      />
      {supported.length ? (
        <p className="material-format-note">
          {t("materials.limits", {
            types: supported.map((item) => item.suffix).join(", "),
          })}
        </p>
      ) : null}
      {state.uploading ? (
        <p className="material-progress" role="status">
          {t("materials.uploading", { done, total: state.uploads.length })}
        </p>
      ) : null}
      {state.error ? (
        <p className="form-error" role="alert">
          {state.error}
        </p>
      ) : null}
      <IngestionPanel cid={course.id} uploading={state.uploading} />
      <UploadResultList items={state.uploads} />
      {state.materials ? (
        <MaterialFileList
          files={state.materials.files}
          onDelete={(path) => void state.remove(path)}
        />
      ) : (
        <p role="status">{t("materials.loading")}</p>
      )}
    </main>
  );
}
