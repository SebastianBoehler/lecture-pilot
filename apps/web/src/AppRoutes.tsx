import { lazy, Suspense } from "react";
import { useCopy } from "./study/ui";
import { Proposal } from "./study/Proposal";
import { Today } from "./study/Today";
import { CourseForm } from "./courses/CourseForm";
import { CourseList } from "./courses/CourseList";
import { CourseMaterials } from "./courses/CourseMaterials";
import { CoursePage } from "./courses/CoursePage";
import type { CoursesState } from "./courses/useCourses";
import { useI18n } from "./i18n/i18n";
import { DataPrivacyNote } from "./info/DataPrivacyNote";
import { ProfileView } from "./profile/ProfileView";
import type { LearnerProfileState } from "./profile/useLearnerProfile";
import type { AppRoute } from "./shell/appRoute";

const Worksheet = lazy(() => import("./study/Worksheet"));
const ItemCard = lazy(() => import("./study/ItemCard"));
const Exam = lazy(() => import("./study/Exam"));
const Lesson = lazy(() => import("./study/Lesson"));
type AppRoutesProps = {
  courses: CoursesState;
  learnerProfile: LearnerProfileState;
  route: AppRoute;
  go: (route: AppRoute, replace?: boolean) => void;
};

export function AppRoutes({ courses, learnerProfile, route, go }: AppRoutesProps) {
  const { t } = useI18n();

  const c = useCopy();
  const missing = (title: string, error?: string | null) => (
    <main className="course-screen compact-screen">
      <h1>{title}</h1>
      {error ? (
        <div className="study" role="alert">
          <p>{error}</p>
          <button onClick={() => void courses.refresh()}>{t("courses.retry")}</button>
        </div>
      ) : (
        <p>
          {c(
            "Check the address or choose a course to continue.",
            "Prüfe die Adresse oder wähle einen Kurs, um fortzufahren.",
          )}
        </p>
      )}
      <button className="primary-button" onClick={() => go({ view: "courses" }, true)}>
        {t("courses.title")}
      </button>
    </main>
  );
  switch (route.view) {
    case "missing":
      return missing(c("Page not found", "Seite nicht gefunden"));
    case "courses":
      return (
        <CourseList
          today={
            <Today
              go={go}
              languages={Object.fromEntries((courses.courses ?? []).map((x) => [x.id, x.language]))}
            />
          }
          courses={courses.courses}
          error={courses.error}
          onCreate={() => go({ view: "course-new" })}
          onOpen={(course) => go({ view: "course", courseId: course.id, tab: "today" })}
          onRetry={() => void courses.refresh()}
        />
      );
    case "worksheet":
      return (
        <main className="course-screen">
          <Suspense fallback={<ViewLoadingState />}>
            <Worksheet key={route.worksheetId} wid={route.worksheetId} go={go} />
          </Suspense>
        </main>
      );
    case "course-new":
      return (
        <CourseForm
          onCancel={() => go({ view: "courses" })}
          onSaved={(course) => {
            courses.upsert(course);
            go({ view: "materials", courseId: course.id }, true);
          }}
        />
      );
    case "profile":
      return <ProfileView courses={courses.courses ?? []} learnerProfileState={learnerProfile} />;
    case "privacy":
      return <DataPrivacyNote go={go} />;
  }

  const courseId = route.courseId;
  const course = courses.courses?.find((item) => item.id === courseId);
  if (!course) {
    if (!courses.courses && !courses.error) return <ViewLoadingState />;
    return missing(
      courses.error
        ? c("Couldn’t load the course", "Kurs konnte nicht geladen werden")
        : t("course.notFound"),
      courses.error,
    );
  }
  const openCourse = () => go({ view: "course", courseId, tab: "today" });
  if (route.view === "proposal") return <Proposal cid={courseId} go={go} />;
  if (route.view === "materials")
    return (
      <CourseMaterials
        key={courseId}
        refresh={courses.refresh}
        course={course}
        onBack={openCourse}
      />
    );
  if (route.view === "course-settings") {
    return (
      <CourseForm
        course={course}
        onCancel={openCourse}
        onDeleted={(deletedId) => {
          courses.remove(deletedId);
          go({ view: "courses" }, true);
        }}
        onSaved={(saved) => {
          courses.upsert(saved);
          openCourse();
        }}
      />
    );
  }
  if (route.view !== "course")
    return (
      <main className="course-screen">
        <Suspense fallback={<ViewLoadingState />}>
          {route.view === "attempt" ? (
            <ItemCard cid={courseId} aid={route.attemptId} key={route.attemptId} go={go} />
          ) : route.view === "mock" ? (
            <Exam cid={courseId} mid={route.mockId} key={route.mockId} go={go} />
          ) : (
            <Lesson
              activity={route.activity}
              practice={route.practice}
              cid={courseId}
              conceptId={route.conceptId}
              key={route.conceptId}
              go={go}
            />
          )}
        </Suspense>
      </main>
    );
  return (
    <CoursePage
      go={go}
      key={courseId}
      course={course}
      tab={route.tab}
      onMaterials={() => go({ view: "materials", courseId })}
      onSettings={() => go({ view: "course-settings", courseId })}
    />
  );
}

function ViewLoadingState() {
  const { t } = useI18n();
  return (
    <div className="route-loading" aria-busy="true">
      <p role="status">{t("app.loadingView")}</p>
    </div>
  );
}
