import { useState } from "react";
import { useI18n } from "../i18n/i18n";
import { usePlanText } from "../i18n/planNotes";
import { formatLectureDate } from "../shared/lectureDate";
import { routePath, type Go } from "../shell/appRoute";
import type { Allocation, Entry } from "./types";

export function useEntryText() {
  const text = usePlanText();
  const { t } = useI18n();
  return (entry: Entry) => {
    const { code, params } = entry.text;
    if (entry.hide_method_title && ["learn", "learn_lesson", "lesson", "probe"].includes(code))
      return [t("study.neutral")];
    return text({
      code,
      params: {
        ...params,
        pulled_forward: entry.pulled_forward || params.pulled_forward,
        overdue_days: entry.overdue_days ?? params.overdue_days,
      },
    });
  };
}
export function PlanDetails({
  day,
  go,
  entries = day.entries,
}: {
  day: Allocation;
  go: Go;
  entries?: Entry[];
}) {
  const { locale, t } = useI18n();
  const text = usePlanText(),
    describe = useEntryText();
  const [all, show] = useState(false);
  const { deadline_risk: risk, days_remaining: days, exam_date: date, next_action: action } = day;
  const proposal = { view: "proposal", courseId: day.course_id } as const;
  const allEntries = [...entries, ...day.pending];
  const hidden = allEntries.filter((entry) => entry.hide_method_title);
  const hiddenIds = new Set(hidden.flatMap((entry) => entry.concept_ids ?? []));
  const later = entries.filter(
    (e, i) =>
      action?.kind !== "set" &&
      e.entry_id !== action?.entry_id &&
      !e.worksheet_id &&
      !e.mock_id &&
      !(e.item_ids?.length && e.item_id === null && e.kind !== "resume") &&
      (!action?.beyond_today || i > 0),
  );
  const messages = day.messages.filter(
    (n) =>
      n.code !== day.waiting?.code &&
      !(risk && n.code === "topics_at_risk") &&
      !(action && n.code === "spent_today") &&
      !(
        (action?.kind === "set" || hidden.length > 0) &&
        ("title" in n.params || "titles" in n.params || "prerequisite" in n.params)
      ),
  );
  if (!date && !risk && !messages.length && !later.length && days == null) return null;
  return (
    <div className="plan-below">
      {!!later.length && (
        <section>
          <div className="row">
            <h2>{t("study.after")}</h2>
            <strong>
              {t("study.minutes", { n: later.reduce((v, e) => v + e.est_minutes, 0) })}
            </strong>
          </div>
          <ol start={2}>
            {later.slice(0, all ? undefined : 3).map((e, i) => {
              const [title, reason] = describe(
                e.concept_ids?.some((id) => hiddenIds.has(id))
                  ? { ...e, hide_method_title: true }
                  : e,
              );
              const check = e.text.code === "placement";
              return (
                <li key={e.entry_id}>
                  <span aria-hidden="true">{String(i + 2).padStart(2, "0")}</span>
                  <div>
                    <strong>{title}</strong>
                    {!check && reason && <small>{reason}</small>}
                  </div>
                  <b>{t("study.minutes", { n: e.est_minutes })}</b>
                </li>
              );
            })}
          </ol>
          {!all && later.length > 3 && (
            <button className="text-action" onClick={() => show(true)}>
              {t("study.more", { n: later.length })}
            </button>
          )}
        </section>
      )}
      <aside>
        {(date || days != null) && (
          <h2>
            {days === 0
              ? t("study.examToday")
              : days === 1
                ? t("study.examTomorrow")
                : days && days > 1
                  ? t("study.examDays", { days })
                  : t("study.exam")}
          </h2>
        )}
        {date && <strong>{formatLectureDate(date, locale)}</strong>}
        {risk && (
          <>
            <p>{t("study.gap")}</p>
            <a
              href={routePath(proposal)}
              onClick={(e) => {
                if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
                e.preventDefault();
                go(proposal);
              }}
            >
              {t("study.view")}
            </a>
          </>
        )}
        {messages.map((n, i) => (
          <p key={i}>
            {text(n)[0]}
            {/* What waits under Keep going is the server's more_available, not a topic count. */}
            {n.code === "pass_first" &&
              day.more_available > 0 &&
              " " + t("study.keepGoingWaiting", { n: day.more_available })}
          </p>
        ))}
      </aside>
    </div>
  );
}
