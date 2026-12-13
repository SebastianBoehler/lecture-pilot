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
it("skips self-mark explicitly and unlocks the tutor after grading succeeds", async () => {
  const a = {
    ...attempt,
    stage: "revealed",
    reveal,
    grade: { ...grade, status: "failed", error: "Provider offline" },
  };
  let retried = false;
  const { click, user } = open(path, (url, _, body) => {
    if (url.endsWith("/stream"))
      return new Response(
        '{"type":"result","result":{"message":"Try again slowly","history_id":"h"}}\n',
      );
    if (url.endsWith("/self-mark")) {
      expect(body).toEqual({ skip: true });
      return { ...a, stage: "graded", self_mark: "skipped" };
    }
    const result = { ...grade, error_severity: "conceptual" };
    if (url.endsWith("/regrade")) {
      retried = true;
      return result;
    }
    if (retried)
      return {
        ...a,
        stage: "correcting",
        correction_allowed: true,
        self_mark: "skipped",
        grade: result,
      };
    return a;
  });
  await screen.findByText("Skip self-mark");
  expect(screen.queryByRole("button", { name: "Expand tutor" })).toBeNull();
  expect(screen.queryByText("Provider offline")).toBeNull();
  await click("Skip self-mark");
  await click("Try grading again");
  expect(await screen.findByText("Conceptual")).toBeVisible();
  await user.click(await screen.findByText("Tutor"));
  await user.type(screen.getByLabelText("Tutor message"), "Help{Enter}");
  expect(await screen.findByText("Try again slowly")).toBeVisible();
});
it("offers post-commit worked help after a failed correction", async () => {
  const { click } = open(path, (url, _, body) => {
    if (url.endsWith("/help")) {
      expect(body).toEqual({ level: "worked_step" });
      return {
        level: "worked_step",
        before_commit: false,
        content_markdown: "Differentiate first",
      };
    }
    return {
      ...attempt,
      stage: "correcting",
      grade,
      criteria_met: [],
      self_mark: "saved",
      reveal,
      help: [{ level: "prompt", before_commit: true, content_markdown: "Original hint" }],
      correction: { markdown: "Wrong", success: false },
    };
  });
  await click("Show worked step");
  expect(screen.queryByText("Original hint")).toBeNull();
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
  expect(await screen.findByRole("button", { name: /write on this device/i })).toBeDisabled();
});
it("waits for self-mark before requesting a withheld grade and gates a late MCQ error", async () => {
  const base = {
    ...attempt,
    stage: "revealed",
    reveal,
    answer: { choice: "a", images: [], could_not_start: false },
  } satisfies import("./attemptTypes").Attempt;
  let ready = false;
  const { click, fetch } = open(path, (url) => {
    if (url.endsWith("/grade")) {
      ready = true;
      return grade;
    }
    if (url.endsWith("/self-mark"))
      return {
        ...base,
        stage: "graded",
        self_mark: "saved",
        criteria_met: [],
        grade: { ...grade, status: "pending" },
      };
    if (ready)
      return {
        ...base,
        stage: "correcting",
        self_mark: "saved",
        criteria_met: [],
        grade,
        correction_allowed: true,
      };
    return { ...base, grade: { ...grade, withheld: true } };
  });
  await screen.findByText("Save self-mark");
  expect(fetch.mock.calls.some(([p]) => p.endsWith("/grade"))).toBe(false);
  await click("Save self-mark");
  expect(await screen.findByLabelText(/Why was your choice wrong/)).toBeVisible();
  expect(screen.queryByText("Next step")).toBeNull();
});
it("requires a correction for a late partial written grade", async () => {
  let ready = false;
  open(path, (url) => {
    const result = { ...grade, named_error: null };
    if (url.endsWith("/grade")) {
      ready = true;
      return result;
    }
    return {
      ...attempt,
      stage: ready ? "correcting" : "graded",
      self_mark: "saved",
      correction_allowed: ready,
      item: { ...item, form: "explain" },
      reveal,
      grade: ready ? result : { ...grade, status: "pending" },
    };
  });
  expect(await screen.findByLabelText("Correct the first faulty step")).toBeVisible();
  expect(screen.queryByText("Next step")).toBeNull();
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
it.each([
  [{ mock_id: "m" }, "exam", root + "/mocks/m"],
  [{ worksheet_id: "w" }, "worksheet", "/worksheets/w"],
] as const)(
  "redirects an issued set question %o without any practice actions",
  async (set, label, target) => {
    const { click } = open(path, (url) =>
      url.endsWith("/attempts/a") ? { ...attempt, ...set } : new Response(null, { status: 404 }),
    );
    await screen.findByText(new RegExp("belongs to your open " + label));
    expect(screen.queryByText("Commit answer")).toBeNull();
    expect(screen.queryByText("Tutor")).toBeNull();
    await click("Resume");
    expect(location.pathname).toBe(target);
  },
);
it("reveals the correct option text when choices were withheld", async () => {
  open(path, () => ({
    ...attempt,
    stage: "revealed",
    variant: "without_choices",
    item: { ...item, choices: [], variant: "without_choices" },
    reveal: { ...reveal, reference_markdown: null, correct_choice_text: "Decreasing" },
  }));
  await screen.findByText("Reference");
  expect(screen.getByText("Decreasing")).toBeVisible();
});
it("removes a draft committed on another tab", async () => {
  const key = "study:" + root + "/study/attempts/a";
  localStorage.setItem(key, "{}");
  localStorage.setItem(key + ":ink", "[]");
  open(path, () => ({ ...attempt, stage: "committed" }));
  await screen.findByText("How confident are you?");
  expect(localStorage.getItem(key)).toBeNull();
  expect(localStorage.getItem(key + ":ink")).toBeNull();
});

it("offers the correction or the next step even when grading failed", async () => {
  const failed = {
    ...attempt,
    stage: "correcting",
    reveal,
    self_mark: "saved",
    criteria_met: [],
    grade: { ...grade, status: "failed", error: "OpenAI API credits are exhausted." },
  };
  const first = open(path, () => ({ ...failed, correction_allowed: true }));
  expect(await screen.findByText("OpenAI API credits are exhausted.")).toBeVisible();
  expect(screen.getByRole("button", { name: "Try grading again" })).toBeVisible();
  expect(screen.getByRole("button", { name: "Check correction" })).toBeVisible();
  first.unmount();
  open(path, () => ({ ...failed, stage: "done", correction_allowed: false }));
  await screen.findByText("OpenAI API credits are exhausted.");
  expect(screen.getByRole("button", { name: /Next step|Return/ })).toBeVisible();
});
