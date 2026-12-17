import { expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { open, root } from "./testStudy";

const lesson = root + "/lessons/c";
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
        return Response.json(
          { detail: { code: "lesson_failed", error: "Provider offline" } },
          { status: 502 },
        ); // FastAPI envelope
      if (!loaded) {
        loaded = true;
        return generating();
      }
      return { markdown: "## Recovered", sources: [], generated_at: "today" };
    });
    expect(await screen.findByText(/Provider offline/)).toBeVisible();
    await click("Try again");
    if (polling) {
      expect(await screen.findByText("Generating lesson…")).toBeVisible();
      expect(screen.queryByText(/Provider offline/)).toBeNull();
    }
    expect(await screen.findByText("Recovered")).toBeVisible();
    expect(calls.slice(-3)).toEqual([
      "POST /lessons/c/regenerate",
      "GET /lessons/c",
      "GET /lessons/c",
    ]);
  },
);

it("rewrites a lesson for what the learner found hard, remembering it by default", async () => {
  const sent: unknown[] = [];
  let rewritten = false;
  const { click, user } = open(lesson, (url, method, body) => {
    if (method === "POST") {
      sent.push(body);
      rewritten = true;
      return generating();
    }
    const text = rewritten ? "## Integrals first" : "## Original";
    return { markdown: text, sources: [], generated_at: rewritten ? "later" : "today" };
  });
  await click("Explain differently");
  await user.type(
    screen.getByRole("textbox", { name: "What was hard to follow?" }),
    "No integrals yet",
  );
  await click("Rewrite lesson");
  expect(await screen.findByText("Integrals first")).toBeVisible();
  expect(sent).toEqual([{ request: "No integrals yet", remember: true }]);
});
