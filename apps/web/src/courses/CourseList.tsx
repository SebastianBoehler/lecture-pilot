import type { ReactNode } from "react";
import { useCopy } from "../study/ui";
import { ChevronRight, Plus } from "lucide-react";

import { useI18n } from "../i18n/i18n";
import { formatLectureDate } from "../shared/lectureDate";
import type { Course } from "../shared/types";

export function CourseList({
  courses,
  error,
  onOpen,
  onCreate,
  onRetry,
  today,
}: {
  today: ReactNode;
  courses: Course[] | null;
  error: string | null;
  onOpen: (course: Course) => void;
  onCreate: () => void;
  onRetry: () => void;
}) {
  const { locale, t } = useI18n();
  const c = useCopy();
  const create = (primary: boolean) => (
    <button
      className={primary ? "primary-button" : "secondary-button"}
      type="button"
      onClick={onCreate}
    >
      <Plus aria-hidden="true" size={16} />
      {t("courses.new")}
    </button>
  );
  return (
    <main className={"course-screen " + (courses?.length ? "course-home" : "compact-screen")}>
      {error && (
        <div role="alert" className="study course-load-error">
          <h2>{c("Couldn’t load all courses", "Nicht alle Kurse konnten geladen werden")}</h2>
          <p>
            {error === "Failed to fetch"
              ? c(
                  "Check that LecturePilot is running on this device.",
                  "Prüfe, ob LecturePilot auf diesem Gerät läuft.",
                )
              : error}
          </p>
          <button onClick={onRetry}>{t("courses.retry")}</button>
        </div>
      )}
      {!courses && !error && (
        <p role="status" aria-busy="true">
          {t("courses.loading")}
        </p>
      )}
      {courses && !courses.length && !error && (
        <>
          <h1>{t("courses.title")}</h1>
          <p>{t("courses.empty")}</p>
          {create(true)}
        </>
      )}
      {!!courses?.length && (
        <>
          <h1 className="visually-hidden">LecturePilot</h1>
          {today}
          <section className="course-directory">
            <header className="course-screen-header">
              <h2>{t("courses.title")}</h2>
              {create(false)}
            </header>
            <ul className="course-list">
              {courses.map((course) => (
                <li key={course.id}>
                  <button
                    aria-label={t("courses.open", { course: course.title })}
                    className="course-list-item"
                    type="button"
                    onClick={() => onOpen(course)}
                  >
                    <ChevronRight aria-hidden="true" size={18} />
                    <span className="course-list-title">{course.title}</span>
                    <span className="course-list-meta">
                      {course.language === "de" ? "Deutsch" : "English"} ·{" "}
                      {t("courses.materials", { count: course.material_count })}
                      {course.exam_date
                        ? ` · ${t("courses.examOn", { date: formatLectureDate(course.exam_date, locale) })}`
                        : ""}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </main>
  );
}
