import { parseBlock } from "./lessonBlock";
import { useState, lazy, Suspense } from "react";
import { hasApiCode } from "../shared/apiRequest";
import { IssueProblem } from "./IssueProblem";
import { useMutation } from "@tanstack/react-query";
import { ComponentBlock } from "../canvas/CanvasInteractiveComponents";
import { course, study, id, write } from "./api";
import { MockGate, useExams } from "./MockGate";
import { useJob, useIssue } from "./query";
import { Loading, Problem, useCopy } from "./ui";
import { Text } from "./AnswerEditor";
import ItemCard from "./ItemCard";
import { Conversation } from "./Session";
import { registerTarget, focusTarget } from "./canvasTargets";
import { Sources } from "./Tutor";
import type { Go } from "../shell/appRoute";
import type { Lesson as Content } from "./types";
import type { Attempt } from "./attemptTypes";
const FunctionPlot = lazy(() => import("./FunctionPlot"));
type Props = {
  cid: string;
  conceptId: string;
  go: Go;
  practice?: { entryId: string; itemId: string };
  activity?: { blockId: string; attemptId: string };
};
export default function Lesson({ cid, conceptId, go, activity, practice }: Props) {
  const c = useCopy();

  const practiceIssue = useIssue(cid, go);
  const path = course(cid) + "/lessons/" + id(conceptId);
  const gate = useExams(cid);
  const query = useJob<Content>(path, (v) => "status" in v, gate.available);
  const regenerate = useMutation({
    mutationFn: () => write(path + "/regenerate"),
    onSuccess: () => query.refetch(),
  });
  if (!gate.available) return <MockGate cid={cid} go={go} gate={gate} />;
  if (hasApiCode(query.error, 502, "lesson_failed")) {
    return (
      <section className="study item">
        <Problem error={query.error} />
        <div className="row">
          {practice && (
            // A planned lesson that cannot be written must not block the day's practice.
            <button
              className="primary-button"
              disabled={practiceIssue.isPending}
              onClick={() =>
                practiceIssue.mutate({
                  entry_id: practice.entryId,
                  item_id: practice.itemId,
                  mode: "new",
                })
              }
            >
              {c("Practise without the lesson", "Ohne Lektion üben")}
            </button>
          )}
          <button disabled={regenerate.isPending} onClick={() => regenerate.mutate()}>
            {c("Try again", "Erneut versuchen")}
          </button>
        </div>
        <IssueProblem cid={cid} go={go} error={practiceIssue.error} />
        <Problem error={regenerate.error} />
      </section>
    );
  }
  const value = query.data;
  if (!value || query.error) return <Loading query={query} />;
  if ("status" in value)
    return <p role="status">{c("Generating lesson…", "Lektion wird erstellt…")}</p>;
  if (activity)
    return (
      <div className="study item">
        <DocumentBody
          activity={activity}
          cid={cid}
          conceptId={conceptId}
          go={go}
          markdown={value.markdown}
        />
        <button onClick={() => go({ view: "lesson", courseId: cid, conceptId }, true)}>
          {c("Back to lesson", "Zurück zur Lektion")}
        </button>
      </div>
    );
  const sections = [...value.markdown.matchAll(/^## +(.+)$/gm)];
  return (
    <div className="study-spread">
      <article className="study lesson-page" key={value.generated_at}>
        <div
          className="study"
          ref={registerTarget("lesson", conceptId)}
          data-revision={value.generated_at}
          data-reading=""
        >
          <DocumentBody cid={cid} conceptId={conceptId} go={go} markdown={value.markdown} />
        </div>
        {practice && (
          <>
            <button
              className="primary-button"
              disabled={practiceIssue.isPending}
              onClick={() =>
                practiceIssue.mutate({
                  entry_id: practice.entryId,
                  item_id: practice.itemId,
                  mode: "new",
                })
              }
            >
              {c("Try the next problem", "Nächste Aufgabe versuchen")}
            </button>
            <IssueProblem cid={cid} go={go} error={practiceIssue.error} />
          </>
        )}
        <div className="row">
          <button onClick={() => go({ view: "course", courseId: cid, tab: "lessons" })}>
            {c("All lessons", "Alle Lektionen")}
          </button>
          <button
            disabled={regenerate.isPending}
            onClick={() => {
              if (window.confirm(c("Replace this lesson?", "Diese Lektion ersetzen?")))
                regenerate.mutate();
            }}
          >
            {c("Regenerate lesson", "Lektion neu erstellen")}
          </button>
        </div>
        <Problem error={regenerate.error} />
      </article>
      <aside className="study study-margin lesson-nav">
        {sections.length > 1 && (
          <nav aria-label={c("In this lesson", "In dieser Lektion")}>
            <h3>{c("In this lesson", "In dieser Lektion")}</h3>
            {sections.map(([, text], i) => (
              <button
                key={i}
                onClick={() => {
                  focusTarget("lesson", conceptId, i);
                }}
              >
                {text}
              </button>
            ))}
          </nav>
        )}
        <Sources sources={value.sources} />
      </aside>
    </div>
  );
}
function DocumentBody({ cid, conceptId, go, markdown, activity }: Props & { markdown: string }) {
  const c = useCopy();

  const issue = useMutation({
    mutationFn: ({ item_id }: { item_id: string; blockId: string }) =>
      write<Attempt>(study(cid) + "/attempts", { item_id, mode: "lesson" }),
    onSuccess: (a, { blockId }) =>
      go(
        {
          view: "lesson",
          courseId: cid,
          conceptId,
          activity: { blockId, attemptId: a.attempt_id },
        },
        true,
      ),
  });
  const chunks = markdown.split(/^:::component[ \t]*\r?\n([\s\S]*?)^:::[ \t]*\r?$/gm);
  return (
    <>
      {chunks.map((chunk, i) => {
        if (i % 2 === 0) return activity ? null : <Text key={i} text={chunk} />;
        const block = parseBlock(chunk);
        if (activity && block?.id !== activity.blockId) return null;
        if (!block)
          return (
            <p role="alert" key={i}>
              {c("Invalid lesson component.", "Ungültiger Lektionsbaustein.")}
            </p>
          );
        const { type, data, title, prompt } = block;
        if ("item_id" in data) {
          const faded = type === "faded_worked_example";
          return (
            <section ref={registerTarget("block", block.id)} key={i} className="line">
              {prompt && <Text text={prompt} />}
              {faded && data.steps && (
                <ol>
                  {data.steps.map((step, index) => (
                    <li key={index}>
                      <strong>{step.title}</strong>
                      <Text text={step.text} />
                    </li>
                  ))}
                </ol>
              )}
              {activity?.blockId === block.id ? (
                <ItemCard
                  lesson={conceptId}
                  cid={cid}
                  aid={activity.attemptId}
                  go={go}
                  key={activity.attemptId}
                />
              ) : (
                <button
                  disabled={issue.isPending}
                  onClick={() => {
                    issue.mutate({ item_id: data.item_id, blockId: block.id });
                  }}
                >
                  {faded
                    ? c("Complete the missing step", "Fehlenden Schritt ergänzen")
                    : (title ?? c("Try this item", "Aufgabe bearbeiten"))}
                </button>
              )}
              {issue.variables?.blockId === block.id && (
                <IssueProblem error={issue.error} cid={cid} go={go} />
              )}
            </section>
          );
        }
        if ("reveal" in data)
          return (
            <div ref={registerTarget("block", block.id)} key={i}>
              <Prediction prompt={prompt ?? title ?? ""} reveal={data.reveal} />
            </div>
          );
        if ("tree" in data)
          return (
            <div ref={registerTarget("block", block.id)} key={i}>
              <Suspense>
                <FunctionPlot spec={data} title={title} />
              </Suspense>
            </div>
          );
        return (
          <div ref={registerTarget("block", block.id)} key={i}>
            <ComponentBlock
              sourceMarker={null}
              className="canvas-block"
              block={{
                type: "component",
                id: block.id,
                items: [],
                caption: title,
                text: prompt,
                component_type: type === "step_trace" ? "process_explorer" : type,
                component_data: data,
              }}
            />
          </div>
        );
      })}
      {!activity && (
        <Conversation
          title={markdown.match(/^# +(.+)$/m)?.[1] ?? c("This lesson", "Diese Lektion")}
          cid={cid}
          scope={{ concept_id: conceptId }}
          go={go}
        />
      )}
    </>
  );
}
function Prediction({ prompt, reveal }: { prompt: string; reveal: string }) {
  const c = useCopy();
  const [guess, setGuess] = useState("");
  const [done, setDone] = useState(false);
  return (
    <section className="line">
      <Text text={prompt} />
      <textarea
        aria-label={c("Your prediction", "Deine Vorhersage")}
        readOnly={done}
        value={guess}
        onChange={(e) => setGuess(e.target.value)}
      />
      {done ? (
        <Text text={reveal} />
      ) : (
        <button disabled={!guess.trim()} onClick={() => setDone(true)}>
          {c("Reveal explanation", "Erklärung anzeigen")}
        </button>
      )}
    </section>
  );
}
