import { expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import {
  allocation,
  entry,
  attempt,
  grade,
  withheld,
  reveal,
  open,
  root,
  mock,
  submitted,
  progress,
  concept,
  item,
} from "./testStudy";

const path = root + "/attempts/a";
const lesson = root + "/lessons/c";
const conflict = (code: string, fields: object = {}) =>
  Response.json({ code, ...fields }, { status: 409 });

it.each([
  [lesson, /Try this item/],
  [root, /Start practice/],
  [root + "/map", /Practice ·/],
] as const)("links to an incompatible open attempt from %s", async (route, button) => {
  const { click, user } = open(route, (url, method) => {
    if (method === "POST")
      return conflict("attempt_open_elsewhere", { attempt_id: "a", mode: "new" });
    if (url === "/lessons/c")
      return {
        markdown:
          ':::component\n{"id":"check","version":1,"type":"mcq_check","data":{"item_id":"i"}}\n:::',
        sources: [],
      };
    if (url === "/study/today")
      return {
        courses: [
          {
            ...allocation,
            entries: [
              {
                ...entry,
                text: { code: "learn", params: { title: "Slopes" } },
                kind: "learn",
                item_id: "i",
              },
            ],
          },
        ],
      };
    if (url === "/knowledge/concepts") return { concepts: [concept], edges: [] };
    if (url === "/knowledge/items") return { items: [{ item, status: "active" }] };
    return attempt;
  });
  if (route.endsWith("/map")) await click(/Slopes/);
  await click(button);
  const link = await screen.findByRole("link", { name: /finish it there/i });
  expect(link).toHaveAttribute("href", path);
  await user.click(link);
  expect(await screen.findByText("Commit answer")).toBeVisible();
  expect(location.pathname).toBe(path);
});

it.each(["reveal", "help"])("returns to confidence on a stale %s conflict", async (step) => {
  let stale = true;
  const { click } = open(path, (url) => {
    if (url.endsWith("/" + step) && stale) {
      stale = false;
      return conflict("confidence_required");
    }
    if (url.endsWith("/reveal")) return { ...attempt, stage: "revealed", reveal };
    if (url.endsWith("/confidence")) return { ...attempt, stage: "rated", confidence: 2 };
    return step === "reveal"
      ? { ...attempt, stage: "rated" }
      : {
          ...attempt,
          stage: "correcting",
          reveal,
          grade,
          self_mark: "saved",
          correction: { markdown: "Wrong", success: false },
          worked_help_available: true,
        };
  });
  await click(step === "reveal" ? "Reveal solution" : "Show worked step");
  expect(await screen.findByText("How confident are you?")).toHaveFocus();
  expect(screen.queryByText("Secret solution")).toBeNull();
  await click(/2 ·/);
  expect(await screen.findByText("Secret solution")).toBeVisible();
});

it("respects dispute_allowed for a could-not-start grade", async () => {
  open(path, () => ({
    ...attempt,
    stage: "done",
    answer: { could_not_start: true, images: [] },
    reveal,
    self_mark: "skipped",
    grade: { ...grade, grader: null, dispute_allowed: false },
  }));
  expect(await screen.findByText(/No answer/)).toBeVisible();
  expect(screen.queryByText("Dispute grade")).toBeNull();
});

it("never skips paper self-mark and conceals withheld feedback", async () => {
  open(path, () => ({ ...attempt, stage: "revealed", paper: true, reveal, grade: withheld }));
  expect(await screen.findByText("Save self-mark")).toBeVisible();
  expect(screen.queryByText("Skip self-mark")).toBeNull();
  expect(screen.getByText(/grade appears after you mark/)).toBeVisible();
  expect(screen.queryByText(/Model|Sign inversion/)).toBeNull();
});

it("reopens the paper checklist on a stale photo submission", async () => {
  vi.stubGlobal(
    "URL",
    class extends URL {
      static createObjectURL() {
        return "blob:test";
      }
      static revokeObjectURL() {}
    },
  );
  let rejected = false;
  const { user, click } = open(root + "/mocks/m", (url) => {
    if (url.endsWith("/photo")) {
      rejected = true;
      return conflict("self_grade_required");
    }
    return {
      ...mock,
      delivery: "paper",
      finished_at: mock.now,
      results: [
        {
          ...attempt,
          paper: true,
          reveal,
          stage: "revealed",
          self_mark: rejected ? "pending" : "saved",
          criteria_met: rejected ? null : [],
        },
      ],
    };
  });
  await user.upload(
    await screen.findByLabelText(/Second opinion/),
    new File(["x"], "x.jpg", { type: "image/jpeg" }),
  );
  await click("Request second opinion");
  expect(await screen.findByText(/Save your self-grade first/)).toBeVisible();
  expect(await screen.findByText("Save self-grade")).toBeEnabled();
  expect(screen.getByLabelText(/Second opinion/)).toBeDisabled();
});

it("hides withheld set errors and totals even when self-mark looks saved", async () => {
  const exam = submitted(mock);
  open(root + "/mocks/m", () => ({
    ...exam,
    results: [
      { ...exam.results[0], grade: { ...withheld, status: "failed", error: "Private outcome" } },
    ],
  }));
  expect(await screen.findByText(/grade appears after you mark/)).toBeVisible();
  expect(screen.queryByText(/Total ·|Sign inversion|Private outcome/)).toBeNull();
});

it("conceals withheld error rows and diagnostic outcomes", async () => {
  const { click } = open(root + "/progress", (url) =>
    url.endsWith("progress")
      ? {
          ...progress,
          error_log: [{ attempt_id: "a", withheld: true, named_error: "Private error" }],
        }
      : {
          log_loss: { fsrs: null, elo: null },
          predictions: [{ model: "elo", key: "i", p: 0.5, attempt_id: "a", withheld: true }],
        },
  );
  expect(await screen.findByText(/Awaiting your mark/)).toBeVisible();
  expect(screen.queryByText(/Private error/)).toBeNull();
  await click(/Diagnostics/);
  expect(await screen.findByRole("cell", { name: /Awaiting your mark/ })).toBeVisible();
  expect(screen.queryByRole("cell", { name: "No" })).toBeNull();
});

it.each([lesson, path])(
  "shows the backend tutor gate and preserves the scoped draft in %s",
  async (route) => {
    const calls: unknown[] = [];
    const { user } = open(route, (url, method, body) => {
      if (method === "POST") {
        calls.push(body);
        return conflict("confidence_required", {
          detail: "Finish rating your answer first.",
          attempt_id: "a",
        });
      }
      return route === lesson
        ? { markdown: "## Lesson", sources: [] }
        : { ...attempt, stage: "done", reveal, grade, self_mark: "saved" };
    });
    await user.click(await screen.findByText("Tutor"));
    await user.type(screen.getByLabelText("Tutor message"), "Question{Enter}");
    expect(await screen.findByText("Finish rating your answer first.")).toBeVisible();
    expect(screen.getByLabelText("Tutor message")).toHaveValue("Question");
    expect(screen.queryByText("Open assisted tutor")).toBeNull();
    expect(calls).toEqual([
      { message: "Question", ...(route === lesson ? { concept_id: "c" } : { attempt_id: "a" }) },
    ]);
  },
);

it("honors withholding on the grade endpoint while the attempt snapshot lags", async () => {
  open(path, (url) =>
    url.endsWith("/grade")
      ? withheld
      : {
          ...attempt,
          stage: "graded",
          self_mark: "saved",
          reveal,
          grade: { ...grade, status: "pending" },
        },
  );
  expect(await screen.findByText(/grade appears after you mark/)).toBeVisible();
  expect(screen.queryByText(/Grading…|Sign inversion|Dispute grade/)).toBeNull();
});

it("offers the first step in the tutor after I didn't know", async () => {
  const asked: unknown[] = [];
  const { click } = open(path, (url, method, body) => {
    if (url === "/study/tutor/stream" && method === "POST") {
      asked.push(body);
      const line = {
        type: "result",
        result: { message: "Start here.", citations: [], history_id: "h1" },
      };
      return new Response(JSON.stringify(line) + "\n", {
        headers: { "Content-Type": "application/x-ndjson" },
      });
    }
    return {
      ...attempt,
      stage: "done",
      answer: { could_not_start: true, images: [] },
      reveal,
      self_mark: "skipped",
      grade: { ...grade, grader: null, dispute_allowed: false },
    };
  });
  await click("Walk me through the first step");
  expect(await screen.findByText("Start here.")).toBeVisible();
  expect(asked).toEqual([
    expect.objectContaining({ message: "Walk me through the first step", attempt_id: "a" }),
  ]);
  expect(screen.queryByRole("button", { name: "Walk me through the first step" })).toBeNull();
});
