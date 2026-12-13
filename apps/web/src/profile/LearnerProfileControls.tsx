import { useCopy } from "../study/ui";
import { useState } from "react";
import { BrainCircuit } from "lucide-react";

import { useI18n } from "../i18n/i18n";
import { LearnerPersonalizationEditor } from "./LearnerPersonalizationEditor";
import { LearnerCourseFiles } from "../lesson/LearnerCourseFiles";
import type { Course } from "../shared/types";
import type { LearnerProfileState } from "./useLearnerProfile";

const systemPreferences = new Set([
  "learning_goal",
  "onboarding_completed",
  "personalization_setup_completed",
  "background",
  "example_interests",
]);

export function LearnerProfileControls({
  courses,
  state,
}: {
  courses: Course[];
  state: LearnerProfileState;
}) {
  const c = useCopy();
  const { t } = useI18n();
  const [pending, setPending] = useState(false);
  const profile = state.profile;
  if (state.loading && !profile) {
    return (
      <section className="learner-profile-section" aria-labelledby="learning-profile-heading">
        <div className="profile-section-intro">
          <h2 id="learning-profile-heading">{t("profile.learning.title")}</h2>
        </div>
        <p className="profile-status" role="status">
          {t("profile.learning.loading")}
        </p>
      </section>
    );
  }
  if (!profile)
    return state.error ? (
      <div className="study" role="alert">
        <p>{state.error}</p>
        <button onClick={() => void state.refresh()}>{t("courses.retry")}</button>
      </div>
    ) : null;

  const visiblePreferences = Object.entries(profile.preferences).filter(
    ([key]) => !systemPreferences.has(key),
  );
  const courseMemories = profile.courses.filter((course) => course.memory);
  const hasPersonalization = Boolean(
    profile.global_notes || visiblePreferences.length || courseMemories.length,
  );
  async function run(action: () => Promise<void>) {
    setPending(true);
    try {
      await action();
    } catch {
      // useLearnerProfile exposes the failure through state.error.
    } finally {
      setPending(false);
    }
  }

  return (
    <div className="learner-profile-controls">
      <LearnerPersonalizationEditor profile={profile} save={state.saveCalibration} />

      <section className="learner-profile-section" aria-labelledby="stored-memory-heading">
        <div className="profile-section-intro">
          <h2 id="stored-memory-heading">{t("profile.memory.title")}</h2>
          <p>{t("profile.memory.help")}</p>
        </div>
        <div className="profile-section-content">
          {hasPersonalization ? (
            <>
              {profile.global_notes ? (
                <div className="stored-memory-block">
                  <div>
                    <strong>{t("profile.memory.global")}</strong>
                    <p>{profile.global_notes}</p>
                  </div>
                  <button
                    disabled={pending}
                    type="button"
                    onClick={() => void run(() => state.clearMemory())}
                  >
                    {t("profile.memory.clearGlobal")}
                  </button>
                </div>
              ) : null}
              {courseMemories.map((course) => (
                <div className="stored-memory-block" key={course.course_id}>
                  <div>
                    <strong>
                      {courses.find((x) => x.id === course.course_id)?.title ??
                        c("Course unavailable", "Kurs nicht verfügbar")}
                    </strong>
                    <p>{course.memory}</p>
                  </div>
                  <button
                    disabled={pending}
                    type="button"
                    onClick={() => void run(() => state.clearMemory(course.course_id))}
                  >
                    {t("profile.memory.clearCourse")}
                  </button>
                </div>
              ))}
              {visiblePreferences.length ? (
                <div className="preference-list">
                  {visiblePreferences.map(([key, value]) => (
                    <div key={key}>
                      <span>
                        <strong>{key.replaceAll("_", " ")}</strong>
                        <small>{formatValue(value)}</small>
                      </span>
                      <button
                        aria-label={t("profile.preference.remove", { key })}
                        disabled={pending}
                        type="button"
                        onClick={() => void run(() => state.removePreference(key))}
                      >
                        {t("profile.preference.removeShort")}
                      </button>
                    </div>
                  ))}
                </div>
              ) : null}
            </>
          ) : (
            <div className="profile-empty-state">
              <BrainCircuit aria-hidden="true" size={20} />
              <div>
                <strong>{t("profile.memory.empty")}</strong>
                <p>{t("profile.memory.emptyHelp")}</p>
              </div>
            </div>
          )}
        </div>
      </section>

      <LearnerCourseFiles courses={courses} profiles={profile.courses} />
      {state.error ? (
        <p role="alert" className="form-error">
          {state.error}
        </p>
      ) : null}
    </div>
  );
}

function formatValue(value: unknown) {
  return typeof value === "string" ? value : JSON.stringify(value);
}
