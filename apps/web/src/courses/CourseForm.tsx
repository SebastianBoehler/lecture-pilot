import { useId, useState, type FormEvent } from "react";

import { useCopy } from "../study/ui";
import { useI18n } from "../i18n/i18n";
import { createCourse, deleteCourse, updateCourse, type CourseInput } from "../shared/courseApi";
import { errorMessage } from "../shared/errorMessage";
import type { Course, CourseLanguage } from "../shared/types";

/** Creates a course, or edits and deletes an existing one when `course` is given. */
export function CourseForm({
  course,
  onSaved,
  onDeleted,
  onCancel,
}: {
  course?: Course;
  onSaved: (course: Course) => void;
  onDeleted?: (courseId: string) => void;
  onCancel: () => void;
}) {
  const { locale, t } = useI18n();
  const c = useCopy();
  const id = useId();
  const [title, setTitle] = useState(course?.title ?? "");
  const [language, setLanguage] = useState<CourseLanguage>(course?.language ?? locale);
  const [examDate, setExamDate] = useState(course?.exam_date ?? "");
  const [dailyMinutes, setDailyMinutes] = useState(course?.daily_minutes?.toString() ?? "");
  const [examNotes, setExamNotes] = useState(course?.exam_notes ?? "");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (pending || !title.trim()) return;
    const input: CourseInput = {
      title: title.trim(),
      language,
      exam_date: examDate || null,
      daily_minutes: course ? undefined : dailyMinutes ? Number(dailyMinutes) : null,
      exam_notes: examNotes.trim() || null,
    };
    setPending(true);
    setError(null);
    try {
      onSaved(course ? await updateCourse(course.id, input) : await createCourse(input));
    } catch (reason) {
      setError(errorMessage(reason, "The course could not be saved."));
      setPending(false);
    }
  }

  async function remove() {
    if (!course || !window.confirm(t("courseForm.deleteConfirm", { course: course.title }))) return;
    setPending(true);
    setError(null);
    try {
      await deleteCourse(course.id);
      onDeleted?.(course.id);
    } catch (reason) {
      setError(errorMessage(reason, "The course could not be deleted."));
      setPending(false);
    }
  }

  return (
    <main className="course-screen course-editor">
      <form className="course-form" onSubmit={(event) => void submit(event)}>
        <header>
          <h1>{t(course ? "courseForm.editTitle" : "courseForm.createTitle")}</h1>
          <p>
            {course
              ? t("courseForm.help")
              : c(
                  "Next, add your course materials. You can change these details later.",
                  "Als Nächstes fügst du Materialien hinzu. Du kannst diese Angaben später ändern.",
                )}
          </p>
        </header>
        <label htmlFor={`${id}-title`}>{t("courseForm.title")}</label>
        <input
          id={`${id}-title`}
          maxLength={200}
          required
          value={title}
          onChange={(event) => setTitle(event.target.value)}
        />
        <div className="course-fields">
          <div>
            <label htmlFor={`${id}-language`}>{t("courseForm.language")}</label>
            <select
              id={`${id}-language`}
              value={language}
              onChange={(event) => setLanguage(event.target.value as CourseLanguage)}
            >
              <option value="en">{t("courseForm.language.en")}</option>
              <option value="de">{t("courseForm.language.de")}</option>
            </select>
          </div>
          <div>
            <label htmlFor={`${id}-exam-date`}>{t("courseForm.examDate")}</label>
            <input
              id={`${id}-exam-date`}
              type="date"
              value={examDate}
              onChange={(event) => setExamDate(event.target.value)}
            />
          </div>
        </div>
        <details open={!!course}>
          <summary>{c("Exam details (optional)", "Prüfungsdetails (optional)")}</summary>
          <div className="exam-options">
            {!course && (
              <>
                <label htmlFor={`${id}-minutes`}>{t("courseForm.dailyMinutes")}</label>
                <input
                  id={`${id}-minutes`}
                  inputMode="numeric"
                  max={1440}
                  min={1}
                  step={1}
                  type="number"
                  value={dailyMinutes}
                  onChange={(event) => setDailyMinutes(event.target.value)}
                />
              </>
            )}
            <label htmlFor={`${id}-notes`}>{t("courseForm.examNotes")}</label>
            <textarea
              aria-describedby={`${id}-notes-help`}
              id={`${id}-notes`}
              maxLength={10000}
              rows={4}
              value={examNotes}
              onChange={(event) => setExamNotes(event.target.value)}
            />
            <p className="course-form-help" id={`${id}-notes-help`}>
              {t("courseForm.examNotesHelp")}
            </p>
          </div>
        </details>
        {error ? (
          <p className="form-error" role="alert">
            {error}
          </p>
        ) : null}
        <div className="course-form-actions">
          <button className="primary-button" disabled={pending || !title.trim()} type="submit">
            {pending ? t("courseForm.saving") : t(course ? "courseForm.save" : "courseForm.create")}
          </button>
          <button className="secondary-button" disabled={pending} type="button" onClick={onCancel}>
            {t("courseForm.cancel")}
          </button>
        </div>
      </form>
      {course ? (
        <section className="course-removal">
          <p>
            {c(
              "Deleting this course permanently removes its materials and your progress.",
              "Wenn du diesen Kurs löschst, gehen alle Materialien und dein Fortschritt dauerhaft verloren.",
            )}
          </p>
          <button
            className="danger-button"
            disabled={pending}
            type="button"
            onClick={() => void remove()}
          >
            {t("courseForm.delete")}
          </button>
        </section>
      ) : null}
    </main>
  );
}
