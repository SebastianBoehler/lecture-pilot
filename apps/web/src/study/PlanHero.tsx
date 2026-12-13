import { lazy, Suspense, type ReactNode } from "react";
import { Play } from "lucide-react";
import { useI18n } from "../i18n/i18n";
import { knowledge } from "./api";
import { hue, useAreas } from "./areas";
import { useRead } from "./query";
import type { Allocation, Entry, Graph } from "./types";
const Poster = lazy(() => import("./poster/Poster"));

export function PlanHero({
  day,
  entry,
  title,
  children,
  global,
  lang,
}: {
  day: Allocation;
  entry?: Entry;
  title: string;
  children: ReactNode;
  global: boolean;
  lang?: string; // the course language: a topic title hyphenates by its own language's rules
}) {
  const { t } = useI18n();
  const cid = day.course_id;
  const concept =
    entry && !entry.hide_method_title && day.next_action?.kind !== "set"
      ? entry.concept_ids?.[0]
      : undefined;
  const areas = useAreas(cid, !!concept && !global);
  const graph = useRead<Graph>(knowledge(cid) + "/concepts", !!areas.length);
  const areaId = graph.data?.concepts?.find((x) => x.id === concept)?.area_id;
  const area = areas.find((x) => x.id === areaId);
  const teach =
    concept &&
    day.next_action?.kind === "entry" &&
    (entry?.kind === "learn" || entry?.kind === "lesson");
  const heading =
    teach && typeof entry.text.params.title === "string" ? entry.text.params.title : title;
  return (
    <div
      className="plan-hero"
      data-neutral={entry?.hide_method_title || undefined}
      data-area={hue(area)}
      data-teach={teach || undefined}
    >
      <div>
        <h2 lang={heading !== title ? lang : undefined}>{heading}</h2>
        {children}
        {!!entry?.est_minutes && <strong>{t("study.minutes", { n: entry.est_minutes })}</strong>}
      </div>
      {teach && !global && (
        <Suspense>
          <Poster cid={cid} concept={concept} />
        </Suspense>
      )}
    </div>
  );
}

export function StartBar({
  day,
  label,
  disabled,
  start,
}: {
  day: Allocation;
  label: string;
  disabled: boolean;
  start: () => void;
}) {
  const { t } = useI18n();
  const { spent_today_minutes: spent, time_available: total } = day;
  const time = t("study.studied", { spent, total });
  return (
    <div className="start-bar">
      <button className="primary-button" disabled={disabled} onClick={start}>
        <Play size={17} fill="currentColor" aria-hidden="true" />
        {label}
      </button>
      <div>
        <strong>{time}</strong>
        <span>{t("study.left", { left: Math.max(0, total - spent) })}</span>
        {total > 0 && <progress value={Math.min(spent, total)} max={total} aria-label={time} />}
      </div>
    </div>
  );
}
