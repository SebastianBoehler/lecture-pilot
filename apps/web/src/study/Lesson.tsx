import { useState, lazy, Suspense } from "react";
import { hasApiCode } from "../shared/apiRequest";
import { IssueProblem } from "./IssueProblem";
import { useMutation } from "@tanstack/react-query";
import { ComponentBlock } from "../canvas/CanvasInteractiveComponents";
import type { CanvasComponentData } from "../canvas/canvasTypes";
import { course, study, id, write } from "./api";
import { MockGate, useExams } from "./MockGate";
import { useJob } from "./query";
import { Loading, Problem, useCopy } from "./ui";
import { Text } from "./AnswerEditor";
import ItemCard from "./ItemCard";
import { Sources, Tutor } from "./Tutor";
import type { Go } from "../shell/appRoute";
import type { Lesson as Content } from "./types";
import type { Attempt } from "./attemptTypes";
import type { PlotSpec } from "./FunctionPlot";
import { isPlotNode } from "./plotTree";
const FunctionPlot = lazy(() => import("./FunctionPlot"));
type Props = {
  cid: string;
  conceptId: string;
  go: Go;
  activity?: { blockId: string; attemptId: string };
};
export default function Lesson({ cid, conceptId, go, activity }: Props) {
  const c = useCopy();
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
        <button disabled={regenerate.isPending} onClick={() => regenerate.mutate()}>
          {c("Try again", "Erneut versuchen")}
        </button>
        <Problem error={regenerate.error} />
      </section>
    );
  }
  const value = query.data;
  if (!value || query.error) return <Loading query={query} />;
  if ("status" in value)
    return <p role="status">{c("Generating lesson…", "Lektion wird erstellt…")}</p>;
  return (
    <div className="study-spread">
      <article className="study lesson-page" key={value.generated_at}>
        <DocumentBody
          activity={activity}
          cid={cid}
          conceptId={conceptId}
          go={go}
          markdown={value.markdown}
        />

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
      <aside className="study study-margin">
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
        if (i % 2 === 0) return <Text key={i} text={chunk} />;
        const block = parseBlock(chunk);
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
            <section key={i} className="line">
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
          return <Prediction key={i} prompt={prompt ?? title ?? ""} reveal={data.reveal} />;
        if ("tree" in data)
          return (
            <Suspense key={i}>
              <FunctionPlot spec={data} title={title} />
            </Suspense>
          );
        return (
          <ComponentBlock
            key={i}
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
        );
      })}
      {!activity && <Tutor cid={cid} scope={{ concept_id: conceptId }} />}
    </>
  );
}
type Block = {
  type: string;
  id: string;
  title?: string;
  prompt?: string;
  data:
    | { item_id: string; steps?: { title: string; text: string }[] }
    | { reveal: string }
    | PlotSpec
    | CanvasComponentData;
};
function validParameters(parameters: unknown) {
  return (
    !!parameters &&
    typeof parameters === "object" &&
    Object.entries(parameters).every(
      ([key, value]) => ["a", "b", "c"].includes(key) && Number.isFinite(value),
    )
  );
}
function validSteps(steps: unknown) {
  return (
    Array.isArray(steps) &&
    steps.length > 0 &&
    steps.every((s) => typeof s?.title === "string" && typeof s.text === "string")
  );
}
function parseBlock(text: string): Block | null {
  try {
    const b = JSON.parse(text);
    if (
      !b ||
      b.version !== 1 ||
      typeof b.id !== "string" ||
      !b.id ||
      !b.data ||
      typeof b.data !== "object" ||
      [b.title, b.prompt].some((v) => v != null && typeof v !== "string")
    )
      return null;
    const data = b.data;
    switch (b.type) {
      case "faded_worked_example":
        return typeof data.item_id === "string" &&
          data.item_id &&
          (data.steps == null ? !!b.prompt : validSteps(data.steps))
          ? b
          : null;
      case "mcq_check":
      case "numeric_answer":
      case "formula_answer":
      case "ordering":
        return typeof data.item_id === "string" && data.item_id ? b : null;
      case "predict_reveal":
        return !("item_id" in data) && typeof data.reveal === "string" ? b : null;
      case "function_plot":
        return !("item_id" in data || "reveal" in data) &&
          typeof data.expression === "string" &&
          isPlotNode(data.tree) &&
          validParameters(data.parameters)
          ? b
          : null;
      case "step_trace":
        return !("item_id" in data || "reveal" in data || "tree" in data) && validSteps(data.steps)
          ? b
          : null;
      default:
        return null;
    }
  } catch {
    return null;
  }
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
