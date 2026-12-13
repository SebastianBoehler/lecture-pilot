import { useI18n } from "../i18n/i18n";
import { formatLectureDate } from "../shared/lectureDate";
import type { Lecture } from "../shared/types";
import { WorkspaceResetControl, type WorkspaceResetSelection } from "./WorkspaceResetControl";

export function LessonToolbar({
  lecture,
  resetDisabled,
  onReset,
}: {
  lecture: Lecture;
  resetDisabled: boolean;
  onReset: (options: WorkspaceResetSelection) => Promise<void>;
}) {
  const { locale, t } = useI18n();
  return (
    <div className="lesson-toolbar">
      <div className="lesson-toolbar-context">
        <p className="lesson-context">
          {lecture.date
            ? t("lesson.contextDated", {
                number: lecture.number,
                date: formatLectureDate(lecture.date, locale),
              })
            : t("lesson.context", { number: lecture.number })}
        </p>
      </div>
      <div className="lesson-toolbar-actions">
        <WorkspaceResetControl disabled={resetDisabled} onReset={onReset} />
      </div>
    </div>
  );
}
