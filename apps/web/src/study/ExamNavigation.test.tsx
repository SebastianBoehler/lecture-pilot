import { expect, it } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import {
  attempt,
  reveal,
  grade,
  mock,
  open,
  root,
  item,
  submitted,
  allocation,
  progress,
} from "./testStudy";
it("keeps local work across question changes while saving the previous answer", async () => {
  const saved: string[] = [];
  const { click, user } = open(root + "/mocks/m", (url, method, data) => {
    if (method === "PUT") {
      saved.push(String((data as FormData).get("markdown")));
      return { images: [] };
    }
    return {
      ...mock,
      items: [
        { ...item, form: "explain" },
        { ...item, id: "j", stem: "Choose the intercept" },
      ],
    };
  });
  await user.type(await screen.findByLabelText("Your answer"), "local work");
  await click("Next question");
  expect(screen.queryByLabelText("Your answer")).toBeNull();
  await click("Previous");
  expect(screen.getByLabelText("Your answer")).toHaveValue("local work");
  await waitFor(() => expect(saved.at(-1)).toBe("local work"));
});
it("blocks creation if the preview fails", async () => {
  const { fetch } = open(
    root + "/exam",
    () => null,
    [],
    [],
    Response.json({ detail: "No questions" }, { status: 409 }),
  );
  await screen.findByText(/No questions/);
  expect(screen.getByRole("button", { name: "Start practice exam" })).toBeDisabled();
  expect(
    fetch.mock.calls.some(([u, init]) => u.endsWith("/mocks") && init?.method === "POST"),
  ).toBe(false);
});

it("self-marks a browser exam in place and advances to the next open question", async () => {
  let saved = false;
  const { click } = open(root + "/mocks/m", (url, method, body) => {
    const first = {
      ...attempt,
      grade,
      reveal,
      stage: "revealed",
      mock_id: "m",
      self_mark: saved ? "saved" : "pending",
    };
    if (method === "POST" && url.endsWith("/attempts/a/self-mark")) {
      expect(body).toEqual({ criteria_met: [] });
      saved = true;
      return { ...first, self_mark: "saved" };
    }
    return {
      ...mock,
      submitted_at: mock.now,
      summary: { withheld: true },
      results: [
        first,
        {
          ...first,
          attempt_id: "b",
          self_mark: "pending",
          item: { ...item, id: "j", stem: "Choose the intercept" },
        },
      ],
    };
  });
  await click("Save self-mark");
  expect(await screen.findByText("Choose the intercept")).toBeVisible();
  expect(screen.queryByText(/Total ·/)).toBeNull();
  expect(location.pathname).toBe(root + "/mocks/m");
});
it("takes an unprepared course to materials without opening an exam", async () => {
  const { fetch } = open(
    root + "/exam",
    () => Response.json({ detail: "Prepare course" }, { status: 409 }),
    [],
    [],
    Response.json({ detail: "Prepare course" }, { status: 409 }),
  );
  expect(await screen.findByRole("button", { name: "Open materials" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Start practice exam" })).toBeNull();
  expect(
    fetch.mock.calls.some(([u, init]) => u.endsWith("/mocks") && init?.method === "POST"),
  ).toBe(false);
});
it("jumps within a long review and focuses the selected question", async () => {
  const { user } = open(root + "/mocks/m", () => ({
    ...mock,
    submitted_at: mock.now,
    summary: { withheld: true },
    results: Array.from({ length: 24 }, (_, i) => ({
      ...attempt,
      item: { ...item, id: String(i), stem: "Problem " + (i + 1) },
      attempt_id: String(i),
      grade,
      reveal,
      stage: "revealed",
      mock_id: "m",
      self_mark: "pending",
    })),
  }));
  const picker = await screen.findByLabelText("Go to question");
  await user.selectOptions(picker, "23");
  expect(await screen.findByText("Problem 24")).toBeVisible();
  expect(screen.getByRole("heading", { name: "Question 24" })).toHaveFocus();
});

it("highlights the open correction and returns from the attempt to the updated review", async () => {
  const exam = submitted(mock);
  const answer = { ...exam.results[0], self_mark: "not_needed" };
  let corrected = false;
  const { click, user } = open(root + "/mocks/m", (url) => {
    const current = corrected
      ? { ...answer, correction_allowed: false, correction: { markdown: "Invert", success: true } }
      : answer;
    if (url.endsWith("/attempts/a")) return current;
    if (url.endsWith("/correction")) {
      corrected = true;
      return { success: true, feedback_markdown: "Yes" };
    }
    if (url === "/study/today") return { courses: [allocation] };
    return {
      ...exam,
      results: [
        {
          ...answer,
          attempt_id: "b",
          item: { ...item, id: "j" },
          correction_allowed: false,
          grade: { ...grade, score: 1, outcome: "passed" },
        },
        current,
      ],
    };
  });
  await screen.findByText("Exam results");
  expect(screen.getByText("Needs review · 1 / 2")).toBeVisible();
  expect(screen.getByRole("button", { name: "Question 2 Correction open" })).toHaveAttribute(
    "aria-current",
    "step",
  );
  await click("Correct this answer");
  await user.type(await screen.findByLabelText("Correct the first faulty step"), "Invert");
  await click("Check correction");
  await click("Return to exam");
  await screen.findByText("Needs review · 0 / 2");
  expect(screen.getByRole("button", { name: "Question 2 Corrected" })).toBeVisible();
  await click("Back to Today");
  expect(location.pathname).toBe(root);
});

it("keeps disputed grades out of totals and links to the resolution controls", async () => {
  const exam = submitted(mock);
  const answer = {
    ...exam.results[0],
    self_mark: "saved",
    correction_allowed: false,
    grade: { ...grade, verified: false, disputed: true, dispute_allowed: false },
  };
  const { click } = open(root + "/mocks/m", (url) =>
    url.endsWith("/attempts/a")
      ? answer
      : {
          ...exam,
          results: [answer],
          summary: { ...exam.summary, unresolved_items: 1, unresolved_item_ids: [item.id] },
        },
  );
  await screen.findByText(/Result incomplete/);
  expect(screen.queryByText(/Total ·/)).toBeNull();
  expect(screen.getByRole("button", { name: "Question 1 Disputed" })).toBeVisible();
  await click("Resolve dispute");
  expect(await screen.findByText("Uphold grade")).toBeVisible();
});

it("links from a submitted paper exam to course progress", async () => {
  const exam = submitted(mock);
  const { click } = open(root + "/mocks/m", (url) => {
    if (url === "/study/progress") return progress;
    if (url === "/study/today") return { courses: [allocation] };
    return {
      ...exam,
      delivery: "paper",
      finished_at: mock.now,
      results: [{ ...exam.results[0], paper: true, self_mark: "saved", criteria_met: [] }],
    };
  });
  await screen.findByText("Paper exam");
  expect(screen.getByRole("button", { name: "View progress" })).toBeVisible();
  await click("View progress");
  expect(await screen.findByText("Exam coverage")).toBeVisible();
});

it("moves past a completed correction to a failed grade and an open correction", async () => {
  const exam = submitted(mock);
  const answer = exam.results[0];
  const { click } = open(root + "/mocks/m", () => ({
    ...exam,
    summary: { ...exam.summary, unresolved_item_ids: ["b"], unresolved_items: 1 },
    results: [
      { ...answer, correction_allowed: false, correction: { success: false } },
      {
        ...answer,
        attempt_id: "b",
        item: { ...item, id: "b" },
        correction_allowed: false,
        grade: { ...grade, status: "failed", verified: false, error: "Provider offline" },
      },
      { ...answer, attempt_id: "c", item: { ...item, id: "c" } },
    ],
  }));
  await screen.findByText("Exam results");
  expect(screen.getByRole("button", { name: "Question 1 Still incorrect" })).toBeVisible();
  expect(screen.getByRole("alert")).toHaveTextContent("Provider offline");
  expect(screen.getByRole("button", { name: "Review and retry grading" })).toBeVisible();
  await click("Next answer to review");
  expect(screen.getByRole("heading", { name: "Question 3" })).toHaveFocus();
});

it("opens the attempt for an uncertain second opinion on paper", async () => {
  const exam = submitted(mock);
  const answer = {
    ...exam.results[0],
    paper: true,
    self_mark: "saved",
    criteria_met: ["s"],
    correction_allowed: false,
    grade: { ...grade, verified: false, uncertain: true },
  };
  const { click } = open(root + "/mocks/m", (url) =>
    url.endsWith("/attempts/a")
      ? answer
      : {
          ...exam,
          delivery: "paper",
          finished_at: mock.now,
          results: [answer],
          summary: { ...exam.summary, unresolved_items: 1, unresolved_item_ids: [item.id] },
        },
  );
  await screen.findByText(/Result incomplete/);
  expect(screen.getByRole("button", { name: "Review grade" })).toBeVisible();
  await click("Review grade");
  expect(await screen.findByRole("button", { name: "Dispute grade" })).toBeVisible();
});
