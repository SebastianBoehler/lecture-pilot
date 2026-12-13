import { useMutation } from "@tanstack/react-query";
import { useI18n } from "../i18n/i18n";
import type { Go } from "../shell/appRoute";
import { knowledge, study, write } from "./api";
import { Loading, Problem, percent } from "./ui";
import { usePlan, useRead } from "./query";
import type { Graph } from "./types";

export function Proposal({ cid, go }: { cid: string; go: Go }) {
  const { t } = useI18n();
  const plan = usePlan();
  const risk = plan.data?.courses.find((day) => day.course_id === cid)?.deadline_risk;
  const proposal = risk?.proposal;
  const ids = proposal?.concept_ids ?? [];
  const topics = useRead<Graph>(knowledge(cid) + "/concepts", !!ids.length);
  // Lowest exam weight first: what the learner gives up matters least at the top.
  const affected = (topics.data?.concepts.filter((x) => ids.includes(x.id)) ?? []).sort(
    (a, b) => a.exam_weight - b.exam_weight,
  );
  const back = () => go({ view: "course", courseId: cid, tab: "today" }, true);
  const accept = useMutation({
    mutationFn: async () => {
      if (
        !proposal ||
        proposal.accept.path !== study(cid) + "/overrides" ||
        proposal.accept.method !== "POST"
      )
        throw Error(t("study.changed"));
      const { path, body, method } = proposal.accept;
      await write(path, body, method);
    },
    onSuccess: back,
  });
  return (
    <main className="course-screen compact-screen study">
      <h1>{t("study.proposal")}</h1>
      {!plan.data || plan.error ? (
        <Loading query={plan} />
      ) : !risk || !proposal ? (
        <p>{t("study.noRisk")}</p>
      ) : (
        <>
          <p>{t("study.risk", { capacity: risk.capacity_minutes, needed: risk.needed_minutes })}</p>
          {proposal.kind === "deprioritise" && (
            <strong>{t("study.drop", { count: ids.length })}</strong>
          )}
          {ids.length > 0 &&
            (!topics.data || topics.error ? (
              <Loading query={topics} />
            ) : affected.length !== ids.length ? (
              <p role="alert">{t("study.changed")}</p>
            ) : (
              <ul className="proposal-topics">
                {affected.map((x) => (
                  <li key={x.id}>
                    {x.title} · {percent(x.exam_weight)}
                  </li>
                ))}
              </ul>
            ))}
          {risk.unavoidable && <p>{t("study.unavoidable")}</p>}
          <button
            className="primary-button"
            disabled={accept.isPending || !!topics.error || affected.length !== ids.length}
            onClick={() => accept.mutate()}
          >
            {proposal.kind === "deprioritise"
              ? t("study.apply")
              : t("study.add", { minutes: proposal.minutes_per_day! })}
          </button>
          <Problem error={accept.error} />
        </>
      )}
      <button className="text-action" disabled={accept.isPending} onClick={back}>
        {t("study.return")}
      </button>
    </main>
  );
}
