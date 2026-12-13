import type { LectureProgress } from "./dashboardLectureProgress";
import { useI18n } from "../i18n/i18n";
import { formatLectureDate } from "../shared/lectureDate";
import type { Lecture } from "../shared/types";

export function DashboardLectureRow({
  isNew = false,
  lecture,
  progress,
  onOpen,
}: {
  isNew?: boolean;
  lecture: Lecture;
  progress?: LectureProgress;
  onOpen: (lecture: Lecture) => void;
}) {
  const { locale, t } = useI18n();
  return (
    <article className="lecture-row">
      <div className="lecture-number">{lecture.number}</div>
      <div className="lecture-summary">
        <h4>{lecture.title}</h4>
        {lecture.date ? (
          <p>
            <time dateTime={lecture.date}>{formatLectureDate(lecture.date, locale)}</time>
          </p>
        ) : null}
        {isNew || progress ? (
          <p className="lecture-status-tags">
            {isNew ? (
              <span className="lecture-tag is-new" title={t("dashboard.newBadgeTitle")}>
                {t("dashboard.newBadge")}
              </span>
            ) : null}
            {progress ? <ProgressTag progress={progress} /> : null}
          </p>
        ) : null}
      </div>
      <button className="lecture-open-button" type="button" onClick={() => onOpen(lecture)}>
        {t("dashboard.openLecture", { number: lecture.number })}
      </button>
    </article>
  );
}

function ProgressTag({ progress }: { progress: LectureProgress }) {
  const { t } = useI18n();
  if (progress.completed) {
    return <span className="lecture-tag is-complete">{t("dashboard.progress.completed")}</span>;
  }
  if (!progress.total) return null;
  return (
    <span className="lecture-tag">
      {t("dashboard.progress.checks", { passed: progress.passed, total: progress.total })}
    </span>
  );
}
