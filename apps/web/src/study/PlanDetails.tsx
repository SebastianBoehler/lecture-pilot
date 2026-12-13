import { useMutation } from "@tanstack/react-query";
import { usePlanText } from "../i18n/planNotes";
import { knowledge, study, write } from "./api";
import { Loading, Problem, useCopy } from "./ui";
import { useRead } from "./query";
import type { Allocation, Graph } from "./types";

export function PlanDetails({ day, refresh }: { day: Allocation; refresh: () => unknown }) {
  const c = useCopy(),
    text = usePlanText();
  const { deadline_risk: risk, course_id: cid } = day;
  const proposal = risk?.proposal;
  const dropping = proposal?.kind === "deprioritise";
  const topics = useRead<Graph>(knowledge(cid) + "/concepts", dropping);
  const accept = useMutation({
    mutationFn: async () => {
      if (
        !proposal ||
        proposal.accept.path !== study(cid) + "/overrides" ||
        proposal.accept.method !== "POST"
      )
        throw Error(
          c(
            "The plan changed. Reload this page.",
            "Der Plan hat sich geändert. Lade die Seite neu.",
          ),
        );
      await write(proposal.accept.path, proposal.accept.body, proposal.accept.method);
    },
    onSuccess: async () => {
      await refresh();
    },
  });
  const messages = day.messages.filter(
    (n) => n.code !== day.waiting?.code && !(risk && n.code === "topics_at_risk"),
  );
  return (
    <>
      {risk && proposal && (
        <div className="study line">
          <h3>{c("Before the exam", "Bis zur Prüfung")}</h3>
          <p>
            {c(
              "The remaining work needs about " +
                risk.needed_minutes +
                " min. At this pace there are " +
                risk.capacity_minutes +
                " min available.",
              "Die restlichen Aufgaben brauchen etwa " +
                risk.needed_minutes +
                " Min. Bei diesem Tempo bleiben " +
                risk.capacity_minutes +
                " Min.",
            )}
          </p>
          {risk.unavoidable && (
            <p>
              {c(
                "Even with this change, not everything fits before the exam.",
                "Auch damit passt nicht alles bis zur Prüfung.",
              )}
            </p>
          )}
          {dropping &&
            (topics.data ? (
              <details>
                <summary>
                  {c("Topics to set aside", "Vorgeschlagene Themen")} ({proposal.concept_ids.length}
                  )
                </summary>
                <ul className="proposal-topics">
                  {topics.data.concepts
                    .filter((x) => proposal.concept_ids.includes(x.id))
                    .map((x) => (
                      <li key={x.id}>{x.title}</li>
                    ))}
                </ul>
              </details>
            ) : (
              <Loading query={topics} />
            ))}
          <button
            disabled={accept.isPending || (dropping && !topics.data)}
            onClick={() => accept.mutate()}
          >
            {dropping
              ? c(
                  "Set aside " + proposal.concept_ids.length + " topics",
                  proposal.concept_ids.length + " Themen zurückstellen",
                )
              : c(
                  "Add " + proposal.minutes_per_day + " min per day",
                  "Täglich " + proposal.minutes_per_day + " Min. ergänzen",
                )}
          </button>
          <Problem error={accept.error} />
        </div>
      )}
      {day.ready && messages.length > 0 && (
        <details>
          <summary>{c("About today’s plan", "Zum heutigen Plan")}</summary>
          {messages.map((note, index) => (
            <p key={index}>{text(note)[0]}</p>
          ))}
        </details>
      )}
    </>
  );
}
