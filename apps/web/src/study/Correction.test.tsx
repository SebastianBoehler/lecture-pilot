import { expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { open, root, attempt, reveal, grade } from "./testStudy";

const path = root + "/attempts/a";
const failed = {
  ...attempt,
  stage: "done",
  grade,
  criteria_met: [],
  self_mark: "saved",
  reveal,
  help: [{ level: "prompt", before_commit: true, content_markdown: "Original hint" }],
  correction: { markdown: "Wrong", success: false, feedback_markdown: "Not yet." },
};

it("offers post-commit worked help after a failed correction when it exists", async () => {
  const { click } = open(path, (url, _, body) => {
    if (url.endsWith("/help")) {
      expect(body).toEqual({ level: "worked_step" });
      return {
        level: "worked_step",
        before_commit: false,
        content_markdown: "Differentiate first",
      };
    }
    return { ...failed, worked_help_available: true };
  });
  await click("Show worked step");
  expect(screen.queryByText("Original hint")).toBeNull();
  expect(await screen.findByText("Differentiate first")).toBeVisible();
});

it("offers the topic's lesson instead of worked help that does not exist", async () => {
  const { click } = open(path, (url) => {
    if (url.endsWith("/help")) throw Error("no help request expected");
    if (url === "/lessons/c")
      return {
        concept_id: "c",
        markdown: "## Slopes\n\nRise over run.",
        generated_at: "t",
        sources: [],
      };
    return { ...failed, worked_help_available: false };
  });
  expect(await screen.findByText("Still incorrect")).toBeVisible();
  expect(screen.queryByText("Show worked step")).toBeNull();
  expect(screen.queryByText("Related worked example")).toBeNull();
  await click("Open the lesson");
  expect(await screen.findByText("Rise over run.")).toBeVisible();
});

it("asks for a sketch correction in words, since the box takes text", async () => {
  open(path, () => ({
    ...attempt,
    stage: "correcting",
    grade,
    criteria_met: [],
    self_mark: "saved",
    reveal,
    correction_allowed: true,
  }));
  expect(await screen.findByLabelText("Correct the first faulty step")).toHaveAccessibleDescription(
    "For a sketch, describe in words what you would draw.",
  );
});

it.each([
  [3, grade, true],
  [4, { ...grade, outcome: "partial", score: 0.5 }, true],
  [2, grade, false],
  [4, { ...grade, verified: false }, false],
  [4, { ...grade, disputed: true }, false],
  [4, { ...grade, outcome: "passed", score: 1 }, false],
] as const)(
  "prompts reflection only on verified confident misses (%s, %o)",
  async (confidence, result, reflect) => {
    open(path, () => ({
      ...attempt,
      stage: "correcting",
      grade: result,
      self_mark: "saved",
      reveal,
      confidence,
      correction_allowed: true,
    }));
    await screen.findByText(/0(\.5)? \/ 1|1 \/ 1/);
    expect(!!screen.queryByText(/What made your answer seem right/)).toBe(reflect);
  },
);
