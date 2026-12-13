import { useI18n } from "../i18n/i18n";
import type { Course, LearnerCourseProfile } from "../shared/types";

export function LearnerCourseFiles({
  courses,
  profiles,
}: {
  courses: Course[];
  profiles: LearnerCourseProfile[];
}) {
  const { t } = useI18n();
  const titles = new Map(courses.map((course) => [course.id, course.title]));
  const entries = profiles.filter(({ files }) => files.length > 0);
  if (!entries.length) return null;

  return (
    <section className="learner-profile-section" aria-labelledby="learner-files-heading">
      <div className="profile-section-intro">
        <h2 id="learner-files-heading">{t("profile.files.title")}</h2>
        <p>{t("profile.files.help")}</p>
      </div>
      <div className="profile-section-content">
        <div className="learner-course-files">
          {entries.map(({ course_id, files }) => (
            <details key={course_id}>
              <summary>
                <span>
                  <strong>{titles.get(course_id) ?? course_id}</strong>
                  <small>{t("profile.files.count", { count: files.length })}</small>
                </span>
              </summary>
              <div className="learner-file-list">
                {files.map((file) => (
                  <details key={file.path}>
                    <summary>
                      <span title={file.path}>{personalFileLabel(file.path)}</span>
                      <small>{formatBytes(file.size_bytes)}</small>
                    </summary>
                    {file.content ? (
                      <pre>{file.content}</pre>
                    ) : (
                      <p>{t("profile.files.noPreview")}</p>
                    )}
                  </details>
                ))}
              </div>
            </details>
          ))}
        </div>
      </div>
    </section>
  );
}

function formatBytes(bytes: number) {
  if (bytes < 1024) return `${bytes} B`;
  return `${(bytes / 1024).toFixed(1)} KB`;
}

function personalFileLabel(path: string) {
  const match = path.match(
    /^lectures\/([^/]+)\/canvas\/(?:student|components|student-assets)\/(.+)$/,
  );
  return match ? `${match[1]} · ${match[2]}` : path;
}
