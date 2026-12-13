import { lazy, Suspense } from "react";
import type { Go } from "../shell/appRoute";
import { Today } from "../study/Today";
const Concepts = lazy(() => import("../study/Concepts"));
const Exam = lazy(() => import("../study/Exam"));
const Progress = lazy(() => import("../study/Progress"));
import { FolderUp, Settings } from "lucide-react";

import { useI18n } from "../i18n/i18n";
import { formatLectureDate } from "../shared/lectureDate";
import type { Course } from "../shared/types";
import type { CourseTab } from "../shell/appRoute";
import { coursePanelId, courseTabId, CourseTabs } from "./CourseTabs";

export function CoursePage({
  course,
  go,
  tab,
  onTab,
  onMaterials,
  onSettings,
}: {
  course: Course;
  go: Go;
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
      >
        <Suspense fallback={<p role="status">{t("app.loadingView")}</p>}>
          {tab === "today" ? (
            <Today cid={course.id} go={go} />
          ) : tab === "exam" ? (
            <Exam cid={course.id} go={go} />
          ) : tab === "progress" ? (
            <Progress cid={course.id} go={go} />
          ) : (
            <Concepts key={tab} cid={course.id} go={go} lessons={tab === "lessons"} />
          )}
        </Suspense>
      </section>
    </main>
  );
}
