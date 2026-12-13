import { it, expect, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { open, root, item, attempt, grade, reveal } from "./testStudy";

it("records inability to start without sending an answer or revealing feedback", async () => {
  const { click } = open(root + "/attempts/a", (url, method, body) => {
    if (method === "GET") return attempt;
    const form = body as FormData;
    expect(form.get("could_not_start")).toBe("true");
    expect(form.has("choice")).toBe(false);
    return { ...attempt, stage: "rated", answer: { could_not_start: true, images: [] } };
  });
  await click("I can't start");
  await click("Cancel");
  await click("I can't start");
  await click("Confirm");
  expect(await screen.findByText("Reveal solution")).toBeVisible();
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
  mock_id: "m",
  delivery: "browser",
  timed: true,
  now: new Date().toISOString(),
  kind: "mock",
  items: [{ ...item, form: "free_response", choices: [] }],
  answers: {},
  ends_at: new Date(Date.now() + 300000).toISOString(),
};
it("prevents submission if autosave fails, retries the latest edit and submits once", async () => {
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
    if (url === "/knowledge/concepts") return { concepts: [], edges: [] };
  });
  await user.type(await screen.findByLabelText("Your answer"), "123");
  await click("Submit exam");
  await click("Show results");
  await screen.findByRole("button", { name: "Try again" });
  expect(actions).toEqual(["123"]);
  await click("Try again");
  await click("Submit exam");
  await click("Show results");
  expect(await screen.findByText("Exam results")).toBeVisible();
  expect(actions).toEqual(["123", "123", "submit"]);
});
it("locks an expired paper and submits exactly once on resume", async () => {
  let submits = 0;
  open(root + "/mocks/m", (url) => {
    if (url === "/study/mocks/m") return { ...mock, ends_at: "2020-01-01T00:00:00Z" };
    if (url.endsWith("/submit")) {
      submits++;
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
    if (url === "/knowledge/concepts") return { concepts: [], edges: [] };
  });
  await waitFor(() => expect(submits).toBe(1));
  expect(await screen.findByText("Exam results")).toBeVisible();
  expect(screen.queryByLabelText("Your answer")).toBeNull();
});
