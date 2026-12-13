import { it, expect } from "vitest";
import { screen } from "@testing-library/react";
import {
  open,
  root,
  item,
  attempt,
  concept,
  progress,
  grade,
  reveal,
  submitted,
  mock,
} from "./testStudy";

it("asks for graded working alongside a final expression", async () => {
  const { user, click } = open(root + "/attempts/a", (url, method, body) => {
    if (method === "POST") {
      expect((body as FormData).get("numeric")).toBe("x+2");
      expect((body as FormData).get("markdown")).toBe("two steps");
      return { ...attempt, stage: "committed" };
    }
    return {
      ...attempt,
      item: { ...item, form: "derivation", final_answer: "expression", asks_working: true },
    };
  });
  await user.type(await screen.findByLabelText("Final expression"), "x+2");
  await user.type(screen.getByLabelText("Show your working"), "two steps");
  await click("Commit answer");
  expect(await screen.findByText("How confident are you?")).toBeVisible();
});
it("distinguishes unverified and unasked criteria from errors", async () => {
  open(root + "/attempts/a", () => ({
    ...attempt,
    stage: "graded",
    self_mark: "saved",
    reveal,
    grade: {
      ...grade,
      verdicts: [
        { criterion_id: "s", met: false, outcome: "unclear" },
        { criterion_id: "p", met: false, outcome: "not_elicited" },
      ],
    },
  }));
  expect(await screen.findByText("Couldn’t verify")).toBeVisible();
  expect(screen.getByText("Not assessed")).toBeVisible();
  expect(screen.queryByText("Missing")).toBeNull();
});
it("distinguishes delayed passes per facet and does not upgrade same-day success", async () => {
  const { user } = open(root + "/progress", () => ({
    ...progress,
    concepts: [
      {
        ...concept,
        evidence_state: "independent_once",
        delayed_passes: 0,
        counts: { ...concept.counts, attempts: 1 },
        facets: [
          { facet: "apply", state: "demonstrated_after_delay", delayed_passes: 2, observations: 3 },
        ],
      },
    ],
  }));
  await user.click(await screen.findByText("Slopes"));
  expect(screen.getByText("Application")).toBeVisible();
  expect(screen.getByText(/0 of 2 later days/)).toBeVisible();
  expect(screen.getByText(/Mastered · 2 of 2/)).toBeVisible();
});
it("hides a total when the server flags any unresolved item", async () => {
  const exam = submitted(mock);
  open(root + "/mocks/m", () => ({
    ...exam,
    summary: { ...exam.summary, unresolved_items: 1, unresolved_item_ids: ["i"] },
  }));
  await screen.findByText(/Result incomplete/);
  expect(screen.queryByText(/Total ·/)).toBeNull();
});
it("labels settled self-grades separately from verified points on paper", async () => {
  const exam = submitted(mock);
  open(root + "/mocks/m", () => ({
    ...exam,
    delivery: "paper",
    finished_at: mock.now,
    state: "finished",
    results: [
      { ...exam.results[0], paper: true, self_mark: "saved", criteria_met: ["s"], grade: null },
    ],
    summary: { ...exam.summary, score: 1, verified_score: 0, self_graded_score: 1 },
  }));
  expect(await screen.findByText(/Total · 1 \/ 1 · Verified 0 · Self-graded 1/)).toBeVisible();
});
