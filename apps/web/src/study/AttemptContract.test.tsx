import { expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { allocation, entry, attempt, grade, reveal, open, root, concept, item } from "./testStudy";

const path = root + "/attempts/a";
const lesson = root + "/lessons/c";
const conflict = (code: string, fields: object = {}) =>
  Response.json({ code, ...fields }, { status: 409 });
const generating = () => Response.json({ status: "generating" }, { status: 202 });

it.each([false, true])(
  "restarts a failed lesson with POST and polls again (failure during polling: %s)",
  async (polling) => {
    const calls: string[] = [];
    let started = false;
    let loaded = false;
    const { click } = open(lesson, (url, method) => {
      calls.push(method + " " + url);
      if (method === "POST") {
        started = true;
        return generating();
      }
      if (polling && calls.length === 1) return generating();
      if (!started)
        return Response.json({ code: "lesson_failed", error: "Provider offline" }, { status: 502 });
      if (!loaded) {
        loaded = true;
        return generating();
      }
      return { markdown: "## Recovered", sources: [], generated_at: "today" };
    });
    expect(await screen.findByText(/Provider offline/)).toBeVisible();
    await click("Try again");
    expect(await screen.findByText("Recovered")).toBeVisible();
    expect(calls.slice(-3)).toEqual([
      "POST /lessons/c/regenerate",
      "GET /lessons/c",
      "GET /lessons/c",
    ]);
  },
);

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
            entries: [{ ...entry, label: "Start practice", kind: "learn", item_id: "i" }],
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
  const { click } = open(path, (url) => {
    if (url.endsWith("/" + step)) return conflict("confidence_required");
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
        };
  });
  await click(step === "reveal" ? "Reveal solution" : "Show worked step");
  expect(await screen.findByText("How confident are you?")).toHaveFocus();
  expect(screen.queryByText("Secret solution")).toBeNull();
  await click(/2 ·/);
  expect(await screen.findByText("Reveal solution")).toBeVisible();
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
        : { ...attempt, stage: "revealed", reveal };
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
