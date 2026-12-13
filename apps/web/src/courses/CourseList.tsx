import type { ReactNode } from "react";
import { BookOpen, Plus } from "lucide-react";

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
  return (
    <main className="course-screen">
      <header className="course-screen-header">
        <div>
          <h1>{t("courses.title")}</h1>
          <p>{t("courses.subtitle")}</p>
        </div>
        <button className="primary-button" type="button" onClick={onCreate}>
          <Plus aria-hidden="true" size={16} />
          {t("courses.new")}
        </button>
      </header>
      {error ? (
        <div className="form-error" role="alert">
          <p>{error}</p>
          <button className="secondary-button" type="button" onClick={onRetry}>
            {t("courses.retry")}
          </button>
        </div>
      ) : null}
      {!courses && !error ? <p role="status">{t("courses.loading")}</p> : null}
      {courses && !courses.length ? <p className="course-empty">{t("courses.empty")}</p> : null}
      {courses?.length ? (
        <>
          {today}
          <ul className="course-list">
            {courses.map((course) => (
              <li key={course.id}>
                <button
                  aria-label={t("courses.open", { course: course.title })}
                  className="course-list-item"
                  type="button"
                  onClick={() => onOpen(course)}
                >
                  <BookOpen aria-hidden="true" size={18} />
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
        </>
      ) : null}
    </main>
  );
}
