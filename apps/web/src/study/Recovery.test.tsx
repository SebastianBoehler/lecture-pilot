import { it, expect, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import {
  mock as baseMock,
  submitted,
  open,
  root,
  item,
  attempt,
  grade,
  reveal,
  entry,
  allocation,
} from "./testStudy";

it("records inability to start without sending an answer or revealing feedback", async () => {
  const { click } = open(root + "/attempts/a", (url, method, body) => {
    if (method === "GET") return attempt;
    const answer = { could_not_start: true, images: [] };
    if (url.endsWith("/reveal")) return { ...attempt, stage: "revealed", answer, reveal };
    const form = body as FormData;
    expect(form.get("could_not_start")).toBe("true");
    expect(form.has("choice")).toBe(false);
    return { ...attempt, stage: "rated", answer };
  });
  await click("I don't know");
  await click("Cancel");
  await click("I don't know");
  // A failed placement check is taught before it returns, so no day is promised.
  expect(screen.getByText(/practise the topic again/)).not.toHaveTextContent(/tomorrow/);
  await click("Show solution");
  expect(await screen.findByText("Secret solution")).toBeVisible();
  expect(screen.queryByText("How confident are you?")).toBeNull();
});

it("sends Markdown and an attached photo in one multipart answer", async () => {
  vi.stubGlobal(
    "URL",
    class extends URL {
      static createObjectURL() {
        return "blob:test";
      }
      static revokeObjectURL() {}
    },
  );
  const { click, user } = open(root + "/attempts/a", (url, method, body) => {
    if (method === "GET") return { ...attempt, item: { ...item, form: "derivation", choices: [] } };
    const form = body as FormData;
    expect(form.get("markdown")).toBe("$x$");
    expect((form.get("images[]") as File).name).toBe("work.jpg");
    return { ...attempt, stage: "committed" };
  });
  await user.type(await screen.findByLabelText("Your answer"), "$x$");
  await user.upload(
    await screen.findByLabelText("Photo"),
    new File(["image"], "work.jpg", { type: "image/jpeg" }),
  );
  await click("Commit answer");
  expect(await screen.findByText("How confident are you?")).toBeVisible();
});

it("retains ticks while the grader runs and shows the eventual error", async () => {
  let polls = 0;
  const { user, click } = open(root + "/attempts/a", (url) => {
    if (url.endsWith("/self-mark"))
      return { ...attempt, stage: "graded", reveal, criteria_met: ["s"], self_mark: "saved" };
    if (url.endsWith("/grade")) return polls++ ? grade : { status: "pending" };
    if (polls > 1)
      return {
        ...attempt,
        stage: "correcting",
        reveal,
        grade,
        correction_allowed: true,
        criteria_met: ["s"],
        self_mark: "saved",
      };
    return { ...attempt, stage: "revealed", confidence: 3, reveal };
  });
  const check = await screen.findByRole("checkbox", { name: /Correct sign/ });
  await user.click(check);
  expect(polls).toBe(0);
  expect(screen.queryByText("Sign inversion")).toBeNull();
  await click("Save self-mark");
  expect(await screen.findByText("Sign inversion")).toBeVisible();
  expect(check).toBeChecked();
  expect(polls).toBe(2);
});

const mock = {
  ...baseMock,
  items: [{ ...item, form: "free_response", choices: [] }],
} satisfies import("./attemptTypes").Mock;
it("submits despite a failed autosave and identifies the unsaved question in results", async () => {
  vi.stubGlobal("confirm", () => true);
  const actions: string[] = [];
  const { user, click } = open(root + "/mocks/m", (url, method, body) => {
    if (url === "/study/mocks/m") return mock;
    if (method === "PUT") {
      actions.push(String((body as FormData).get("markdown")));
      return actions.length === 1 ? Response.json({ detail: "Disk full" }, { status: 500 }) : null;
    }
    if (url.endsWith("/submit")) {
      actions.push("submit");
      return submitted(mock);
    }
    if (url === "/knowledge/concepts") return { concepts: [], edges: [] };
  });
  await user.type(await screen.findByLabelText("Your answer"), "123");
  await click("Review & finish");
  await click("Submit exam");
  expect(await screen.findByText("Exam results")).toBeVisible();
  expect(screen.getByRole("alert")).toHaveTextContent(/Unsaved edits.*1/);
  expect(actions).toEqual(["123", "submit"]);
});
it("locks an expired browser mock and submits exactly once on resume", async () => {
  let submits = 0;
  open(root + "/mocks/m", (url) => {
    if (url === "/study/mocks/m") return { ...mock, ends_at: "2020-01-01T00:00:00Z" };
    if (url.endsWith("/submit")) {
      submits++;
      return submitted(mock);
    }
    if (url === "/knowledge/concepts") return { concepts: [], edges: [] };
  });
  await waitFor(() => expect(submits).toBe(1));
  expect(await screen.findByText("Exam results")).toBeVisible();
  expect(screen.queryByLabelText("Your answer")).toBeNull();
});
it("restores unsent mock ink and keeps the pad open until the learner attaches or clears it", async () => {
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  localStorage.setItem(
    "study:" + root + "/study/mocks/m/answers/i:ink",
    JSON.stringify([{ points: [[100, 100, 0.5]], pen: true }]),
  );
  open(root + "/mocks/m", () => mock);
  expect(await screen.findByText("Write on this device")).toBeDisabled();
  expect(screen.getByText("Review & finish")).toBeDisabled();
});
it("respects a settled attempt that does not allow corrections despite a partial score", async () => {
  let ready = false;
  open(root + "/attempts/a", (url) => {
    if (url.endsWith("/grade")) {
      ready = true;
      return grade;
    }
    return {
      ...attempt,
      stage: ready ? "done" : "graded",
      reveal,
      self_mark: "saved",
      grade: ready ? grade : { ...grade, status: "pending" },
      correction_allowed: false,
    };
  });
  expect(await screen.findByText("Next step")).toBeVisible();
  expect(screen.queryByText("Check correction")).toBeNull();
});
it("lets the learner retry a failed photo restore without editing the saved text", async () => {
  const key = "study:" + root + "/study/attempts/a";
  localStorage.setItem(
    key,
    JSON.stringify({ markdown: "saved text", images: ["work.jpg"], could_not_start: false }),
  );
  const restore = vi.fn(() => {
    throw Error("Storage unavailable");
  });
  vi.stubGlobal("indexedDB", { open: restore });
  const { click } = open(root + "/attempts/a", () => ({ ...attempt, item: mock.items[0] }));
  await click("Try again");
  await waitFor(() => expect(restore).toHaveBeenCalledTimes(2));
  expect(screen.getByLabelText("Your answer")).toHaveValue("saved text");
});
it("goes from a finished result straight into the next planned question", async () => {
  const next = {
    ...entry,
    entry_id: "2",
    kind: "placement",
    mode: "placement",
    item_id: "i2",
    attempt_ids: [],
    hide_method_title: false,
    text: { code: "placement", params: { title: "Slopes", step: 2, of: 3 } },
  };
  const posted: unknown[] = [];
  const { click } = open(root + "/attempts/a", (url, method, body) => {
    if (url === "/study/today")
      return {
        courses: [
          { ...allocation, next_action: { kind: "entry", entry_id: "2" }, entries: [next] },
        ],
      };
    if (method === "POST") {
      posted.push(body);
      return { ...attempt, attempt_id: "b" };
    }
    if (url.endsWith("/attempts/b")) return { ...attempt, attempt_id: "b" };
    return {
      ...attempt,
      stage: "done",
      reveal,
      self_mark: "saved",
      grade,
      correction_allowed: false,
    };
  });
  await click("Next step");
  expect(await screen.findByText("Commit answer")).toBeVisible();
  expect(posted).toEqual([expect.objectContaining({ entry_id: "2", item_id: "i2" })]);
});
it("names the recovery when another tab already committed this answer", async () => {
  let committed = false;
  const task = { ...attempt, item: { ...item, form: "derivation", choices: [] } };
  const { click, user } = open(root + "/attempts/a", (_, method) => {
    if (method === "POST") {
      committed = true;
      return Response.json(
        {
          detail: "This attempt was already committed with another answer.",
          code: "answer_committed_elsewhere",
        },
        { status: 409 },
      );
    }
    return committed
      ? { ...task, stage: "committed", answer: { markdown: "from the other tab", images: [] } }
      : task;
  });
  await user.type(await screen.findByLabelText("Your answer"), "stale");
  await click("Commit answer");
  expect(await screen.findByText(/already submitted in another tab/)).toBeVisible();
  expect(screen.queryByText(/already committed with another answer/)).toBeNull();
  await click("Load saved answer");
  expect(await screen.findByText("How confident are you?")).toBeVisible();
});
