import { lazy, Suspense, type ReactNode } from "react";
import { FolderUp, Settings } from "lucide-react";

import { CourseSearch } from "../dashboard/CourseSearch";
import { courseProgress } from "../dashboard/dashboardLectureProgress";
import { DashboardLectureRow } from "../dashboard/DashboardLectureRow";
import { NextUpCard } from "../dashboard/NextUpCard";
import type { GateReviewOpening, GateReviewQueueItem } from "../dashboard/reviewQueueTypes";
import { useCourseVisit } from "../dashboard/useCourseVisit";
import { useReviewQueue } from "../dashboard/useReviewQueue";
import { useI18n } from "../i18n/i18n";
import type { LearnerProfileState } from "../profile/useLearnerProfile";
import { formatLectureDate } from "../shared/lectureDate";
import type { Course, Lecture } from "../shared/types";
import type { CourseTab } from "../shell/appRoute";
import { coursePanelId, courseTabId, CourseTabs } from "./CourseTabs";
import { useCourseLectures } from "./useCourseLectures";

const ExamPrepPanel = lazy(() =>
  import("../exam/ExamPrepPanel").then((module) => ({ default: module.ExamPrepPanel })),
);

export type OpenLecture = (
  lecture: Lecture,
  options?: { review?: GateReviewOpening; focusSectionId?: string },
) => void;

export function CoursePage({
  course,
  tab,
  learnerProfileState,
  onTab,
  onOpenLecture,
  onMaterials,
  onSettings,
}: {
  course: Course;
  tab: CourseTab;
  learnerProfileState: LearnerProfileState;
  onTab: (tab: CourseTab) => void;
  onOpenLecture: OpenLecture;
  onMaterials: () => void;
  onSettings: () => void;
}) {
  const { locale, t } = useI18n();
  const { lectures, loading, error } = useCourseLectures(course.id);
  const reviewQueue = useReviewQueue(course.id);
  const visit = useCourseVisit(course.id);
  const profile = learnerProfileState.profile?.courses.find((item) => item.course_id === course.id);
  const progress = courseProgress(lectures, profile);

  function open(lecture: Lecture, options?: Parameters<OpenLecture>[1]) {
    visit.markOpened(course.id, lecture.id);
    onOpenLecture(lecture, options);
  }

  async function openGateReview(item: GateReviewQueueItem) {
    const review = await reviewQueue.open(item);
    const lecture = lectures.find((candidate) => candidate.id === item.lecture_id);
    if (review && lecture) open(lecture, { review });
  }

  const pending = (
    <EmptyState action={t("course.addMaterials")} onAction={onMaterials}>
      {t("course.planPending")}
    </EmptyState>
  );
  const noLessons = loading ? null : (
    <EmptyState action={t("course.addMaterials")} onAction={onMaterials}>
      {t("course.noLessons")}
    </EmptyState>
  );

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
        {error ? (
          <p className="form-error" role="alert">
            {error}
          </p>
        ) : null}
        {reviewQueue.error ? (
          <p className="form-error" role="alert">
            {reviewQueue.error}
          </p>
        ) : null}
        {tab === "today" ? (
          lectures.length ? (
            <NextUpCard
              course={course}
              lectures={lectures}
              passedLectureIds={profile?.passed_lecture_ids ?? []}
              reviewQueue={reviewQueue.queue}
              onOpen={(lecture) => open(lecture)}
              onOpenGateReview={(item) => void openGateReview(item)}
            />
          ) : (
            pending
          )
        ) : null}
        {tab === "map" ? pending : null}
        {tab === "lessons" ? (
          lectures.length ? (
            <>
              <p className="course-progress">
                {t("dashboard.progress.course", {
                  percent: progress.percent,
                  passed: progress.passed,
                  total: progress.total,
                })}
              </p>
              <CourseSearch
                course={course}
                lectures={lectures}
                onOpenSection={(lecture, sectionId) => open(lecture, { focusSectionId: sectionId })}
              />
              <div className="lecture-list">
                {lectures.map((lecture) => (
                  <DashboardLectureRow
                    isNew={visit.newLectureIds.has(lecture.id)}
                    key={lecture.id}
                    lecture={lecture}
                    progress={progress.byLecture.get(lecture.id)}
                    onOpen={(next) => open(next)}
                  />
                ))}
              </div>
            </>
          ) : (
            noLessons
          )
        ) : null}
        {tab === "exam" ? (
          lectures.length ? (
            <Suspense fallback={<p role="status">{t("app.loadingView")}</p>}>
              <ExamPrepPanel
                course={course}
                lectures={lectures}
                onOpenLecture={(lecture) => open(lecture)}
                onProgress={reviewQueue.refresh}
              />
            </Suspense>
          ) : (
            noLessons
          )
        ) : null}
      </section>
    </main>
  );
}

function EmptyState({
  action,
  children,
  onAction,
}: {
  action: string;
  children: ReactNode;
  onAction: () => void;
}) {
  return (
    <div className="course-empty">
      <p>{children}</p>
      <button className="secondary-button" type="button" onClick={onAction}>
        {action}
      </button>
    </div>
  );
}
