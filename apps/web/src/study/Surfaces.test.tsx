import { expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor } from "@testing-library/react";
import {
  mock as baseMock,
  submitted,
  open,
  root,
  item,
  attempt,
  concept,
  progress,
} from "./testStudy";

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
  await click(/Slopes.*30%/);
  await user.click(screen.getByText("Edit topic"));
  const field = screen.getByLabelText("Concept name");
  await user.clear(field);
  await user.type(field, "Gradient");
  await click("Rename");
  expect(await screen.findByRole("heading", { name: "Gradient" })).toBeVisible();
  await click(/Practice ·/);
  expect(await screen.findByRole("radio", { name: "Increasing" })).toBeEnabled();
});
it("polls a generating lesson and renders prediction, trace, an explainer and an inline check", async () => {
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
    ":::component\n" +
      JSON.stringify({
        id: "c-rate",
        type: "explainer",
        version: 1,
        title: "Rate and mean",
        prompt: "Raise the rate.",
        data: {
          insight: "The mean shrinks as 1/a.",
          explainer: {
            x_label: "x",
            y_label: "density",
            x_min: 0,
            x_max: 5,
            y_min: null,
            y_max: null,
            parameters: [{ name: "a", label: "a (rate)", min: 0.5, max: 3, step: 0.5, value: 1 }],
            layers: [
              {
                kind: "curve",
                label: "density",
                tree: ["*", "a", ["exp", ["*", ["neg", "a"], "x"]]],
              },
              { kind: "marker", label: "mean", tree: ["/", 1, "a"] },
            ],
            readouts: [{ label: "E[X]", tree: ["/", 1, "a"] }],
          },
        },
      }) +
      "\n:::",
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
    if (method === "POST") expect(body).toEqual({ mode: "lesson", item_id: "i", lesson_id: "c" });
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
  const rate = await screen.findByRole("slider", { name: /a \(rate\)/ });
  expect(rate).toHaveValue("1");
  expect(screen.getByRole("heading", { name: "Rate and mean" })).toBeVisible();
  expect(screen.getByText("E[X]").nextSibling).toHaveTextContent("1");
  fireEvent.change(rate, { target: { value: "2" } });
  expect(screen.getByText("E[X]").nextSibling).toHaveTextContent("0.5");
  expect(screen.queryByText("The mean shrinks as 1/a.")).toBeNull();
  await click("What to notice");
  expect(screen.getByText("The mean shrinks as 1/a.")).toBeVisible();
  await click("Try this item");
  expect(await screen.findByRole("button", { name: "Commit answer" })).toBeDisabled();
  expect(screen.getByText(/Supported practice/)).toBeVisible();
  expect(window.location.pathname).toBe(root + "/lessons/c/mcq_check/a");
  expect(screen.queryByText("It rises")).toBeNull();
  expect(screen.queryByText("Calculus")).toBeNull();
  await click("Back to lesson");
  await click("Complete the missing step");
  await waitFor(() =>
    expect(window.location.pathname).toBe(root + "/lessons/c/faded_worked_example/a"),
  );
  expect(screen.getByText("Take the derivative.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Commit answer" })).toBeDisabled();
});
it.each(["mock", "sealed"] as const)(
  "saves the last %s response before submission and groups results",
  async (kind) => {
    const mock = { ...baseMock, kind } satisfies import("./attemptTypes").Mock;
    const requests: string[] = [];
    vi.stubGlobal("confirm", () => true);
    const { click, user } = open(root + "/exam", async (url, method, body) => {
      if (url === "/study/today")
        return { courses: [{ course_id: "ml-basics", entries: [{ kind: "sealed_mock" }] }] };
      if (url === "/study/mocks") {
        expect(body).toEqual({
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
          kind,
          minutes: kind === "mock" ? 60 : undefined,
          delivery: "browser",
          timed: true,
        });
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
        return submitted(mock);
      }
      if (url === "/knowledge/concepts") return { concepts: [concept], edges: [] };
    });
    if (kind === "sealed") await user.click(await screen.findByLabelText("Reserved past exam"));
    await screen.findByText("1 question");
    await click("Start practice exam");
    const radio = await screen.findByRole("radio", { name: "Increasing" });
    expect(screen.getByRole("timer")).toHaveTextContent("Remaining");
    await user.click(radio);
    await click("Review & finish");
    expect(radio).toBeDisabled();
    await user.selectOptions(await screen.findByLabelText(/Confidence · 1/), "2");
    await click("Submit exam");
    expect(await screen.findByText("Slopes")).toBeVisible();
    expect(screen.getAllByText(/Sign inversion/)).toHaveLength(2);
    expect(requests).toEqual(["a", "saved", "submit"]);
  },
);
it("distinguishes observed outcomes from experimental diagnostics", async () => {
  const { click } = open(root + "/progress", (url) => {
    if (url.endsWith("/progress"))
      return {
        ...progress,
        calibration: [
          { confidence: 2, rated: 1, verified: 1, unverified: 0, full_credit: 1 },
          { confidence: 3, rated: 2, verified: 2, unverified: 0, full_credit: 1 },
          ...progress.calibration,
        ],
        concepts: [concept],
        error_log: [
          {
            attempt_id: "a",
            ts: "2026-12-13",
            concept_ids: ["c"],
            named_error: "Sign inversion",
            error_severity: "minor",
            corrected: null,
          },
          {
            attempt_id: "b",
            ts: "2026-12-12",
            concept_ids: ["c"],
            named_error: "Lost factor",
            error_severity: "major",
            corrected: true,
          },
          {
            attempt_id: "d",
            ts: "2026-12-11",
            concept_ids: ["c"],
            named_error: "Swapped roles",
            error_severity: "major",
            corrected: false,
          },
        ],
      };
    if (url.endsWith("/diagnostics"))
      return {
        log_loss: { fsrs: null, elo: 0.51 },
        predictions: [{ model: "elo", key: "i", p: 0.6, outcome: 1, attempt_id: "a" }],
      };
  });
  await screen.findByText("Exam coverage");
  expect(screen.getByRole("meter", { name: "Attempted" })).toHaveAttribute("aria-valuenow", "0.6");
  expect(screen.getByRole("meter", { name: "Solved alone" })).toHaveAttribute(
    "aria-valuenow",
    "0.5",
  );
  expect(screen.getByRole("meter", { name: "Mastered after delay" })).toHaveAttribute(
    "aria-valuenow",
    "0.4",
  );
  expect(screen.getByText(/3 of 6 high-confidence/)).toBeVisible();
  expect(screen.getByText(/Total · 5 · Unverified · 3 · Verified · 2/)).toBeVisible();
  expect(screen.getByText(/Sign inversion/)).toHaveTextContent(/Correction open/);
  expect(screen.getByText(/Lost factor/)).toHaveTextContent(/Corrected/);
  expect(screen.getByText(/Swapped roles/)).toHaveTextContent(/Correction not yet right/);
  await click(/Diagnostics/);
  await waitFor(() => expect(screen.getByText(/0.510/)).toBeVisible());
  expect(screen.queryByRole("cell", { name: "i" })).toBeNull();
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
  expect(await screen.findByRole("group", { name: item.stem })).toBeVisible();
});
