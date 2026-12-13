import { FolderUp, Settings } from "lucide-react";

import { useI18n } from "../i18n/i18n";
import { formatLectureDate } from "../shared/lectureDate";
import type { Course } from "../shared/types";
import type { CourseTab } from "../shell/appRoute";
import { coursePanelId, courseTabId, CourseTabs } from "./CourseTabs";

export function CoursePage({
  course,
  tab,
  onTab,
  onMaterials,
  onSettings,
}: {
  course: Course;
  tab: CourseTab;
  onTab: (tab: CourseTab) => void;
  onMaterials: () => void;
  onSettings: () => void;
}) {
  const { locale, t } = useI18n();
  return (
    <main className="course-screen">
      <header className="course-screen-header">
        <div>
          <h1>{course.title}</h1>
          {course.exam_date ? (
            <p>{t("courses.examOn", { date: formatLectureDate(course.exam_date, locale) })}</p>
          ) : null}
        </div>
        <div className="course-header-actions">
          <button className="secondary-button" type="button" onClick={onMaterials}>
            <FolderUp aria-hidden="true" size={16} />
            {t("course.materials")}
          </button>
          <button className="secondary-button" type="button" onClick={onSettings}>
            <Settings aria-hidden="true" size={16} />
            {t("course.settings")}
          </button>
        </div>
      </header>
      <CourseTabs activeTab={tab} onChange={onTab} />
      <section
        aria-labelledby={courseTabId(tab)}
        className="workspace-tab-panel"
        id={coursePanelId(tab)}
        role="tabpanel"
      ></section>
    </main>
  );
}
