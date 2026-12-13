import { CourseForm } from "./courses/CourseForm";
import { CourseList } from "./courses/CourseList";
import { CourseMaterials } from "./courses/CourseMaterials";
import { CoursePage } from "./courses/CoursePage";
import type { CoursesState } from "./courses/useCourses";
import { LearnerOnboarding } from "./dashboard/LearnerOnboarding";
import { useI18n } from "./i18n/i18n";
import { DataPrivacyNote } from "./info/DataPrivacyNote";
import { ProfileView } from "./profile/ProfileView";
import type { LearnerProfileState } from "./profile/useLearnerProfile";
import type { AppRoute } from "./shell/appRoute";

type AppRoutesProps = {
  courses: CoursesState;
  learnerProfile: LearnerProfileState;
  route: AppRoute;
  go: (route: AppRoute, replace?: boolean) => void;
};

export function AppRoutes({ courses, learnerProfile, route, go }: AppRoutesProps) {
  const { t } = useI18n();
  const profile = learnerProfile.profile;
  const needsOnboarding = Boolean(
    profile && (!profile.onboarding_completed || profile.personalization_setup_completed === false),
  );

  switch (route.view) {
    case "courses":
      return (
        <>
          <CourseList
            courses={courses.courses}
            error={courses.error}
            onCreate={() => go({ view: "course-new" })}
            onOpen={(course) => go({ view: "course", courseId: course.id, tab: "today" })}
            onRetry={() => void courses.refresh()}
          />
          {needsOnboarding && profile ? (
            <LearnerOnboarding profile={profile} onComplete={learnerProfile.saveCalibration} />
          ) : null}
        </>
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
      return <DataPrivacyNote />;
  }

  const courseId = route.courseId;
  const course = courses.courses?.find((item) => item.id === courseId);
  if (!course) {
    if (!courses.courses && !courses.error) return <ViewLoadingState />;
    return (
      <main className="course-screen">
        <p className="form-error" role="alert">
          {courses.error ?? t("course.notFound")}
        </p>
      </main>
    );
  }
  const openCourse = () => go({ view: "course", courseId, tab: "today" });
  if (route.view === "materials") return <CourseMaterials course={course} onBack={openCourse} />;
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
  return (
    <CoursePage
      course={course}
      tab={route.view==="lesson"?"lessons":route.tab}
      onMaterials={() => go({ view: "materials", courseId })}
      onSettings={() => go({ view: "course-settings", courseId })}
      onTab={(tab) => go({ view: "course", courseId, tab }, true)}
    />
  );
}

function ViewLoadingState() {
  const { t } = useI18n();
  return (
    <main className="route-loading" aria-busy="true">
      <p role="status">{t("app.loadingView")}</p>
    </main>
  );
}
