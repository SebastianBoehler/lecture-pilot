import { expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { open, root, item, attempt, concept, grade } from "./testStudy";

it("edits a concept and issues the chosen item", async () => {
  let value = concept;
  const { user, click } = open(root + "/map", (url, method, data) => {
    if (url === "/knowledge/concepts") return { concepts: [value], edges: [] };
    if (url === "/knowledge/items") return { items: [{ item, status: "active" }] };
    if (method === "PATCH") {
      value = { ...value, ...(data as object) };
      return value;
    }
    if (url === "/study/attempts") {
      expect(data).toEqual({ mode: "new", item_id: "i" });
      return attempt;
    }
    if (url.endsWith("/a")) return attempt;
  });
  await click(/Slopes/);
  const field = screen.getByLabelText("Concept name");
  await user.clear(field);
  await user.type(field, "Gradient");
  await click("Rename");
  expect(await screen.findByRole("heading", { name: "Gradient" })).toBeVisible();
  await click(/Practice ·/);
  expect(await screen.findByRole("radio", { name: "Increasing" })).toBeEnabled();
});
it("polls a generating lesson and renders prediction, trace, an adjustable plot and an inline check", async () => {
  let reads = 0;
  function component(type: string, data: object) {
    return ":::component\n" + JSON.stringify({ id: type, type, version: 1, data }) + "\n:::";
  }
  const markdown = [
    "## Calculus",
    component("predict_reveal", { reveal: "It rises" }),
    component("step_trace", {
      steps: [
        { title: "First", text: "Begin here" },
        { title: "Second", text: "End here" },
      ],
    }),
    component("function_plot", { function: "linear", a: 1, b: 0, c: 0 }),
    component("mcq_check", { item_id: "i" }),
    component("faded_worked_example", {
      item_id: "i",
      steps: [{ title: "Given", text: "Take the derivative." }],
    }),
  ].join("\n\n");
  const { click, user } = open(root + "/lessons/c", (url, method, body) => {
    if (url === "/lessons/c")
      return reads++
        ? { markdown, sources: [], generated_at: "today" }
        : Response.json({ status: "generating" }, { status: 202 });
    if (method === "POST") expect(body).toEqual({ mode: "lesson", item_id: "i" });
    if (url.includes("/study/attempts")) return { ...attempt, mode: "lesson" };
  });
  expect(await screen.findByText("Generating lesson…")).toBeVisible();
  expect(await screen.findByRole("heading", { name: "Calculus" })).toBeVisible();
  expect(screen.queryByText("It rises")).toBeNull();
  await user.type(screen.getByLabelText("Your prediction"), "up");
  await click("Reveal explanation");
  expect(screen.getByText("It rises")).toBeVisible();
  await click(/2 Second/);
  expect(screen.getByText("End here")).toBeVisible();
  const param = await screen.findByRole("spinbutton", { name: "a" });
  expect(param).toHaveValue(1);
  await click("Try this item");
  expect(await screen.findByRole("button", { name: "Commit answer" })).toBeDisabled();
  expect(screen.getByText(/Supported practice/)).toBeVisible();
  expect(window.location.pathname).toBe(root + "/lessons/c/mcq_check/a");
  await click("Complete the missing step");
  await waitFor(() =>
    expect(window.location.pathname).toBe(root + "/lessons/c/faded_worked_example/a"),
  );
  expect(screen.getByText("Take the derivative.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Commit answer" })).toBeDisabled();
});
it.each(["mock", "sealed"])(
  "saves the last %s response before submission and groups results",
  async (kind) => {
    const mock = {
      mock_id: "m",
      kind,
      delivery: "browser",
      timed: true,
      now: new Date().toISOString(),
      ends_at: new Date(Date.now() + 90000).toISOString(),
      items: [item],
      answers: {},
    };
    const requests: string[] = [];
    vi.stubGlobal("confirm", () => true);
    const { click, user } = open(root + "/exam", async (url, method, body) => {
      if (url === "/study/today")
        return { courses: [{ course_id: "ml-basics", entries: [{ kind: "sealed_mock" }] }] };
      if (url === "/study/mocks") {
        expect(body).toEqual({ kind, delivery: "browser", timed: true });
        return mock;
      }
      if (url === "/study/mocks/m") return mock;
      if (method === "PUT") {
        requests.push(String((body as FormData).get("choice")));
        await new Promise((r) => setTimeout(r, 25));
        requests.push("saved");
        return null;
      }
      if (url.endsWith("/submit")) {
        expect(body).toEqual({ confidence: { i: 2 } });
        requests.push("submit");
        return {
          ...mock,
          summary: {
            by_concept: [
              {
                concept_id: "c",
                title: "Slopes",
                score: 0,
                max_score: 1,
                named_errors: ["Sign inversion"],
              },
            ],
          },
          results: [{ ...attempt, self_mark: "skipped", grade }],
        };
      }
      if (url === "/knowledge/concepts") return { concepts: [concept], edges: [] };
    });
    await click(kind === "sealed" ? "Start sealed paper" : "Start mock");
    const radio = await screen.findByRole("radio", { name: "Increasing" });
    expect(screen.getByRole("timer")).toHaveTextContent("Remaining");
    await user.click(radio);
    await click("Submit exam");
    expect(radio).toBeDisabled();
    await user.selectOptions(await screen.findByLabelText(/Confidence · 1/), "2");
    await click("Show results");
    expect(await screen.findByText("Slopes")).toBeVisible();
    expect(screen.getAllByText(/Sign inversion/)).toHaveLength(2);
    expect(requests).toEqual(["a", "saved", "submit"]);
  },
);
it("distinguishes observed outcomes from experimental diagnostics", async () => {
  const { click } = open(root + "/progress", (url) => {
    if (url.endsWith("/progress"))
      return {
        coverage: { by_weight: 1, touched_weight: 0.6, demonstrated_weight: 0.4 },
        calibration: [{ confidence: 4, rated: 5, verified: 4, unverified: 1, full_credit: 2 }],
        self_graded: { passes: 5, verified_passes: 2, unverified_passes: 3 },
        offloading: {
          assisted_attempts: 2,
          attempts_committed: 7,
          solution_or_worked_step_before_attempt: 1,
        },
        concepts: [concept],
        error_log: [
          {
            attempt_id: "a",
            ts: "2026-12-13",
            concept_ids: ["c"],
            named_error: "Sign inversion",
            error_severity: "minor",
          },
        ],
      };
    if (url.endsWith("/diagnostics"))
      return {
        log_loss: { fsrs: null, elo: 0.51 },
        predictions: [{ model: "elo", key: "i", p: 0.6, outcome: 1, attempt_id: "a" }],
      };
  });
  expect(await screen.findByText(/2 of 4 high-confidence/)).toBeVisible();
  expect(screen.getByText(/Unverified · 3 · Verified · 2/)).toBeVisible();
  expect(screen.getByText(/Sign inversion/)).toBeVisible();
  await click(/Diagnostics/);
  await waitFor(() => expect(screen.getByText(/0.510/)).toBeVisible());
});
it("submits a numeric answer idempotently after a transport failure", async () => {
  const keys: string[] = [];
  const { click, user } = open(root + "/attempts/a", (url, method, data) => {
    if (method === "GET") return { ...attempt, item: { ...item, form: "numeric", choices: [] } };
    const body = data as FormData;
    expect(body.get("numeric")).toBe("9");
    keys.push(String(body.get("idempotency_key")));
    if (keys.length === 1) return Response.json({ detail: "Lost connection" }, { status: 503 });
    return { ...attempt, stage: "committed" };
  });
  await user.type(await screen.findByLabelText("Numeric answer"), "9");
  await click("Commit answer");
  expect(await screen.findByText(/Lost connection/)).toBeVisible();
  await click("Commit answer");
  await screen.findByRole("button", { name: /1.*Guessing/ });
  expect(keys).toEqual(["a", "a"]);
});
it("conceals reserved items and requires consent before spending one", async () => {
  const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValue(true);
  vi.stubGlobal("confirm", confirm);
  const { click, fetch } = open(root + "/map", (url) => {
    if (url === "/knowledge/concepts") return { concepts: [concept], edges: [] };
    if (url === "/knowledge/items")
      return { items: [{ item, status: "active", reserved: true, evidence_state: "supported" }] };
    return attempt;
  });
  await click(/Slopes/);
  await screen.findByText(/Reserved for a delayed/);
  expect(screen.queryByText(item.stem)).toBeNull();
  await click(/Practice ·/);
  expect(fetch.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
  await click(/Practice ·/);
  expect(await screen.findByText(item.stem)).toBeVisible();
});
