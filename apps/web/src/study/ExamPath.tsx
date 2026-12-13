import { useI18n } from "../i18n/i18n";
import { formatLectureDate } from "../shared/lectureDate";
import { usePlan } from "./query";
import { Loading } from "./ui";
import type { Concept } from "./types";

const dayMs = 86_400_000;
export function calendar(today: string, exam: string) {
  const start = Date.parse(today);
  const days = (Date.parse(exam) - start) / dayMs;
  if (!Number.isInteger(days) || days < 0) return [];
  const weeks = days > 14 ? Math.floor((days - 7) / 7) : 0;
  const date = (offset: number) => new Date(start + offset * dayMs).toISOString().slice(0, 10);
  return Array.from({ length: days - weeks * 6 + 1 }, (_, i) => ({
    date: date(i < weeks ? i * 7 : i + weeks * 6),
    weekEnd: i < weeks ? date(i * 7 + 6) : null,
  }));
}

export function ExamPath({ cid, concepts }: { cid: string; concepts: Concept[] }) {
  const { t, locale } = useI18n();
  const plan = usePlan();
  const today = plan.data?.date;
  const day = plan.data?.courses?.find((d) => d.course_id === cid);
  if (plan.error || !plan.data) return <Loading query={plan} />;
  if (!day || !today) return null;
  const exam = day.exam_date;
  const steps = today && exam ? calendar(today, exam) : [];
  const counts = [
    [
      t("study.demonstrated"),
      concepts.filter((c) => c.evidence_state === "demonstrated_after_delay").length,
    ],
    [
      t("study.new"),
      new Set(
        day.entries
          .filter((e) => e.kind === "learn" || e.kind === "lesson")
          .flatMap((e) => e.concept_ids),
      ).size,
    ],
    [
      t("study.reviews"),
      day.entries.filter(
        (e) => e.kind === "review" && !e.pulled_forward && (!e.due_on || e.due_on <= today),
      ).length,
    ],
  ] as const;
  const label = new Intl.DateTimeFormat(locale, {
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });
  return (
    <section className="study exam-path">
      <div className="row">
        <h2 className="page-heading">
          {steps.length ? t("study.path") : t("course.tab.progress")}
        </h2>
        {exam && <strong>{t("courses.examOn", { date: formatLectureDate(exam, locale) })}</strong>}
      </div>
      {!!steps.length && (
        <ol>
          {steps.map(({ date, weekEnd }, i) => (
            <li key={date}>
              <time dateTime={date} aria-current={i === 0 ? "date" : undefined}>
                <b>
                  {date === exam
                    ? t("study.exam")
                    : i === 0
                      ? t("study.today")
                      : weekEnd
                        ? t("study.week", { n: i + 1 })
                        : label.format(new Date(date))}
                </b>
                {weekEnd ? (
                  <span>
                    {label.format(new Date(date))} –<br />
                    {label.format(new Date(weekEnd))}
                  </span>
                ) : i === 0 || date === exam ? (
                  <span>{label.format(new Date(date))}</span>
                ) : null}
              </time>
            </li>
          ))}
        </ol>
      )}
      <dl className="path-counts">
        {counts.map(([name, count]) => (
          <div key={name}>
            <dt>{name}</dt>
            <dd>{count}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
