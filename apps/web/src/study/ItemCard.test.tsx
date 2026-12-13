import { it, expect, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { attempt, grade, reveal, open, root, item } from "./testStudy";
const path = root + "/attempts/a";
const committed = {
  ...attempt,
  stage: "committed",
  answer: { choice: "a", images: [], could_not_start: false },
};
const rated = { ...committed, stage: "rated", confidence: 4 };
const revealed = { ...rated, stage: "revealed", reveal };
it("requires MCQ confirmation, commits once, rates before revealing, self-marks, disputes and corrects", async () => {
  const calls: string[] = [];
  let marked = false,
    disputed = false;
  const reviewed = () => ({
    ...revealed,
    stage: disputed ? "done" : "correcting",
    correction_allowed: !disputed,
    criteria_met: ["s"],
    self_mark: "saved",
    grade: { ...grade, disputed },
  });
  const { user, click } = open(path, (url, method, body) => {
    calls.push(url);
    switch (url.split("/").at(-1)) {
      case "a":
        return marked ? reviewed() : { ...attempt, reveal, grade };
      case "answer": {
        const data = body as FormData;
        expect(data.get("choice")).toBe("a");
        expect(data.get("idempotency_key")).toBeTruthy();
        return committed;
      }
      case "confidence":
        expect(body).toEqual({ confidence: 4 });
        return rated;
      case "reveal":
        return revealed;
      case "grade":
        return grade;
      case "self-mark":
        expect(body).toEqual({ criteria_met: ["s"] });
        marked = true;
        return reviewed();
      case "dispute":
        disputed = true;
        return { ...grade, disputed: true };
      case "resolve":
        disputed = false;
        expect(body).toEqual({ resolution: "upheld" });
        return grade;
      case "correction":
        expect(body).toEqual({ choice: "b", markdown: "negative" });
        return { success: true, feedback_markdown: "Fixed the sign" };
    }
  });
  await user.click(await screen.findByRole("radio", { name: "Increasing" }));
  expect(screen.getByRole("group", { name: item.stem })).toBeVisible();
  expect(calls).toEqual(["/study/attempts/a"]);
  expect(screen.queryByText("Secret solution")).toBeNull();
  expect(screen.queryByText("Sign inversion")).toBeNull();
  await user.dblClick(screen.getByRole("button", { name: "Commit answer" }));
  await screen.findByRole("button", { name: /4.*Very sure/ });
  expect(calls.filter((s) => s.endsWith("/answer"))).toHaveLength(1);
  expect(screen.queryByText("Secret solution")).toBeNull();
  expect(screen.getByText("How confident are you?")).toHaveFocus();
  await click(/4.*Very sure/);
  expect(await screen.findByText("Secret solution")).toBeVisible();
  expect(calls.filter((s) => s.endsWith("/reveal"))).toHaveLength(1);
  expect(screen.getByText("Reference")).toHaveFocus();
  expect(screen.queryByText("Sign inversion")).toBeNull();
  expect(screen.getByText("Sign is wrong")).toBeVisible();
  await user.click(screen.getByRole("checkbox", { name: /Correct sign/ }));
  await click("Save self-mark");
  expect(await screen.findByText(/0 \/ 1 · Model/)).toHaveFocus();
  await click("Dispute grade");
  await click("Uphold grade");
  await screen.findByRole("button", { name: "Dispute grade" });
  expect(screen.queryByText("Next step")).toBeNull();
  await user.type(screen.getByLabelText(/Why was your choice wrong/), "negative");
  expect(screen.getByText("Check correction")).toBeDisabled();
  await user.click(screen.getByRole("radio", { name: "Decreasing" }));
  await click("Check correction");
  expect(await screen.findByText("Fixed the sign")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Check correction" })).toBeNull();
});
it("resumes a committed attempt without issuing, submitting or revealing again", async () => {
  const { fetch } = open(path, () => committed);
  expect(await screen.findByRole("button", { name: /1.*Guessing/ })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Commit answer" })).toBeNull();
  expect(fetch.mock.calls.filter(([url]) => url.includes("attempts"))).toHaveLength(1);
});
it("confirms assistance before opening a hint or streaming tutor help", async () => {
  const { user, click, fetch } = open(path, (url, _, body) => {
    if (url.endsWith("/help")) return { level: "prompt", content_markdown: "Draw a line" };
    if (url.endsWith("/stream")) {
      expect(body).toEqual({ message: "Why?", assisted: true, attempt_id: "a" });
      return new Response(
        'data: {"type":"delta","text":"See "}\n\ndata: {"type":"result","result":{"message":"See page","citations":[{"material_digest":"source123","page":3}]}}\n\n',
      );
    }
    return attempt;
  });
  await click("Get a hint");
  expect(fetch.mock.calls.some(([s]) => s.endsWith("/help"))).toBe(false);
  await click("Continue with assistance");
  expect(await screen.findByText("Draw a line")).toBeVisible();
  await user.click(screen.getByText("Tutor"));
  expect(screen.queryByLabelText("Tutor message")).toBeNull();
  await click("Open assisted tutor");
  await user.type(screen.getByLabelText("Tutor message"), "Why?{Enter}");
  expect(await screen.findByText("See page")).toBeVisible();
  expect(screen.queryByText(/Sources/)).toBeNull();
  expect(screen.queryByText("source123")).toBeNull();
});
it("reorders by keyboard and sends ordered ids", async () => {
  let order = "";
  const { user, click } = open(path, (url, _, data) => {
    if (url.endsWith("/answer")) {
      order = String((data as FormData).get("ordering"));
      return committed;
    }
    return {
      ...attempt,
      item: {
        ...item,
        form: "ordering",
        choices: [],
        ordering_steps: item.choices,
      },
    };
  });
  const handle = await screen.findByRole("button", { name: "Move step 1" });
  expect(screen.getByText("Commit answer")).toBeDisabled();
  handle.focus();
  await user.keyboard("{ArrowDown}");
  await click("Commit answer");
  await waitFor(() => expect(order).toBe('["b","a"]'));
});

it("commits with Ctrl+Enter and rates confidence with a number key", async () => {
  const calls: string[] = [];
  const { user } = open(path, (url, _method, body) => {
    calls.push(url);
    switch (url.split("/").at(-1)) {
      case "a":
        return attempt;
      case "answer":
        return committed;
      case "confidence":
        expect(body).toEqual({ confidence: 2 });
        return rated;
      case "reveal":
        return revealed;
    }
  });
  await user.click(await screen.findByRole("radio", { name: "Increasing" }));
  expect(screen.getByRole("button", { name: "Commit answer" })).toHaveAttribute(
    "aria-keyshortcuts",
    "Control+Enter Meta+Enter",
  );
  await user.keyboard("{Control>}{Enter}{/Control}");
  await waitFor(() => expect(screen.getByText("How confident are you?")).toHaveFocus());
  await user.keyboard("2");
  expect(await screen.findByText("Secret solution")).toBeVisible();
  expect(calls.filter((s) => s.endsWith("/answer"))).toHaveLength(1);
  expect(calls.filter((s) => s.endsWith("/confidence"))).toHaveLength(1);
});

it("focuses the first choice of a multiple-choice item and needs a choice to commit", async () => {
  vi.stubGlobal("matchMedia", (query: string) => ({ matches: true, media: query }));
  const { user } = open(path, () => attempt);
  const first = await screen.findByRole("radio", { name: "Increasing" });
  await waitFor(() => expect(first).toHaveFocus());
  const working = screen.queryByRole("textbox");
  if (working) await user.type(working, "some working");
  expect(screen.getByRole("button", { name: "Commit answer" })).toBeDisabled();
  await user.click(first);
  expect(screen.getByRole("button", { name: "Commit answer" })).toBeEnabled();
  vi.unstubAllGlobals();
});

it("commits with Ctrl+Enter even when focus fell back to the page", async () => {
  const calls: string[] = [];
  const { user } = open(path, (url) => {
    calls.push(url);
    return url.endsWith("/answer") ? committed : attempt;
  });
  await user.click(await screen.findByRole("radio", { name: "Increasing" }));
  (document.activeElement as HTMLElement).blur();
  await user.keyboard("{Control>}{Enter}{/Control}");
  await waitFor(() => expect(calls.filter((s) => s.endsWith("/answer"))).toHaveLength(1));
});
