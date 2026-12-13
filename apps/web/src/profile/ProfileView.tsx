import { ShieldCheck } from "lucide-react";

import { useI18n } from "../i18n/i18n";
import type { Course } from "../shared/types";
import { LearnerProfileControls } from "./LearnerProfileControls";
import type { LearnerProfileState } from "./useLearnerProfile";

export function ProfileView({
  courses,
  learnerProfileState,
}: {
  courses: Course[];
  learnerProfileState: LearnerProfileState;
}) {
  const { t } = useI18n();
  return (
    <main className="profile-screen">
      <section className="profile-panel" aria-labelledby="profile-heading">
        <header className="profile-view-header">
          <div className="profile-heading-copy">
            <h1 id="profile-heading">{t("profile.title")}</h1>
            <p>{t("profile.subtitle")}</p>
          </div>
        </header>
        <div className="profile-control-note">
          <ShieldCheck aria-hidden="true" size={18} />
          <div>
            <strong>{t("profile.control.title")}</strong>
            <p>{t("profile.control.help")}</p>
          </div>
        </div>
        <LearnerProfileControls courses={courses} state={learnerProfileState} />
      </section>
    </main>
  );
}
