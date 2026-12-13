import { expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { open, root, item, attempt, reveal, grade } from "./testStudy";
const path = root + "/attempts/a";
it("accepts an explicit unchanged order and ignores authored labels", async () => {
  let answer: unknown;
  const { click } = open(path, (_, method, body) => {
    if (method === "POST") answer = (body as FormData).get("ordering");
    return {
      ...attempt,
      item: {
        ...item,
        form: "ordering",
        ordering_steps: [
          { id: "zz", text: "Step Z" },
          { id: "xx", text: "Step X" },
        ],
        subparts: [{ label: "1", stem: "Private label" }],
      },
    };
  });
  await click("Keep this order");
  expect(screen.queryByText(/Private label/)).toBeNull();
  await click("Commit answer");
  await waitFor(() => expect(answer).toBe('["zz","xx"]'));
});
it("restores free response, served hints and clears the draft on commit", async () => {
  const read = () => ({
    ...attempt,
    variant: "without_choices",
    help: [{ level: "prompt", content_markdown: "Previously opened" }],
    help_used: ["prompt"],
  });
  const first = open(path, read);
  await first.user.type(await screen.findByLabelText("Your answer"), "from memory");
  expect(screen.queryByText("Increasing")).toBeNull();
  first.unmount();
  const second = open(path, (_, method, body) => {
    if (method === "GET") return read();
    expect((body as FormData).get("markdown")).toBe("from memory");
    return { ...read(), stage: "committed" };
  });
  expect(await screen.findByDisplayValue("from memory")).toBeVisible();
  expect(screen.getByText("Previously opened")).toBeVisible();
  await second.click("Commit answer");
  await screen.findByText("How confident are you?");
  second.unmount();
  open(path, read);
  expect(await screen.findByLabelText("Your answer")).toHaveValue("");
});
it("skips self-mark explicitly and retries failed grading without losing tutor history", async () => {
  const a = {
    ...attempt,
    stage: "revealed",
    reveal,
    grade: { ...grade, status: "failed", error: "Provider offline" },
  };
  const { click, user } = open(path, (url, _, body) => {
    if (url.endsWith("/stream"))
      return new Response(
        '{"type":"result","result":{"message":"Try again slowly","history_id":"h"}}\n',
      );
    if (url.endsWith("/self-mark")) {
      expect(body).toEqual({ skip: true });
      return { ...a, self_mark: "skipped" };
    }
    if (url.endsWith("/regrade")) return { ...grade, error_severity: "conceptual" };
    return a;
  });
  await user.click(await screen.findByText("Tutor"));
  await user.type(screen.getByLabelText("Tutor message"), "Help{Enter}");
  await screen.findByText("Try again slowly");
  expect(screen.queryByText("Provider offline")).toBeNull();
  await click("Skip self-mark");
  await click("Try grading again");
  expect(await screen.findByText("Conceptual")).toBeVisible();
  expect(screen.getByText("Try again slowly")).toBeVisible();
});
it("offers post-commit worked help after a failed correction", async () => {
  const { click } = open(path, (url, _, body) => {
    if (url.endsWith("/help")) {
      expect(body).toEqual({ level: "worked_step" });
      return { level: "worked_step", content_markdown: "Differentiate first" };
    }
    return {
      ...attempt,
      stage: "correcting",
      grade,
      criteria_met: [],
      self_mark: "saved",
      reveal,
      correction: { markdown: "Wrong", success: false },
    };
  });
  await click("Show worked step");
  expect(await screen.findByText("Differentiate first")).toBeVisible();
});
it("keeps a concept tutor question when an open attempt requires consent", async () => {
  const calls: unknown[] = [];
  const { user, click } = open(root + "/lessons/c", (url, method, body) => {
    if (method === "GET") return { markdown: "## Concept", sources: [] };
    calls.push(body);
    if (calls.length === 1)
      return Response.json({ detail: "Open attempt", attempt_id: "a" }, { status: 409 });
    return new Response('{"type":"result","result":{"message":"Assisted reply"}}\n');
  });
  await user.click(await screen.findByText("Tutor"));
  await user.type(screen.getByLabelText("Tutor message"), "Question{Enter}");
  await click("Open assisted tutor");
  expect(screen.getByLabelText("Tutor message")).toHaveValue("Question");
  await user.type(screen.getByLabelText("Tutor message"), "{Enter}");
  expect(await screen.findByText("Assisted reply")).toBeVisible();
  expect(calls).toEqual([
    { concept_id: "c", message: "Question" },
    { concept_id: "c", message: "Question", assisted: true },
  ]);
});
it("blocks commit when the draft contains unattached handwriting", async () => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  localStorage.setItem(
    "study:" + root + "/study/attempts/a:ink",
    JSON.stringify([{ points: [[100, 100, 0.5]], pen: true }]),
  );
  const { user } = open(path, () => ({ ...attempt, item: { ...item, form: "derivation" } }));
  await user.type(await screen.findByLabelText("Your answer"), "unfinished");
  expect(screen.getByText("Commit answer")).toBeDisabled();
  expect(screen.getByText(/Attach or clear/)).toBeVisible();
});
it("waits for self-mark before requesting a withheld grade and gates a late MCQ error", async () => {
  const base = {
    ...attempt,
    stage: "graded",
    reveal,
    correction_allowed: false,
    answer: { choice: "a", images: [] },
  };
  const { click, fetch } = open(path, (url) => {
    if (url.endsWith("/grade")) return grade;
    if (url.endsWith("/self-mark"))
      return { ...base, self_mark: "saved", criteria_met: [], grade: { status: "pending" } };
    return { ...base, grade: { status: "done", withheld: true } };
  });
  await screen.findByText("Save self-mark");
  expect(fetch.mock.calls.some(([p]) => p.endsWith("/grade"))).toBe(false);
  await click("Save self-mark");
  expect(await screen.findByLabelText(/Why was your choice wrong/)).toBeVisible();
  expect(screen.queryByText("Return to plan")).toBeNull();
});
it("requires a correction for a late partial written grade", async () => {
  open(path, (url) =>
    url.endsWith("/grade")
      ? { ...grade, named_error: null }
      : {
          ...attempt,
          stage: "graded",
          self_mark: "saved",
          correction_allowed: false,
          item: { ...item, form: "explain" },
          reveal,
          grade: { status: "pending" },
        },
  );
  expect(await screen.findByLabelText("Correct the first faulty step")).toBeVisible();
  expect(screen.queryByText("Return to plan")).toBeNull();
});
it("refuses an existing independent attempt in the visible lesson", async () => {
  open(root + "/lessons/c/check/a", (url) =>
    url === "/lessons/c"
      ? {
          markdown:
            ':::component\n{"id":"check","version":1,"type":"mcq_check","data":{"item_id":"i"}}\n:::',
          sources: [],
        }
      : attempt,
  );
  await screen.findByText(/This attempt belongs to independent practice/);
  expect(screen.queryByText("Commit answer")).toBeNull();
});
