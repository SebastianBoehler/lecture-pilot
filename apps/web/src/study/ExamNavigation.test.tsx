import { expect, it } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { attempt, reveal, grade, mock, open, root, item } from "./testStudy";
it("keeps local work across question changes while saving the previous answer", async () => {
  const saved: string[] = [];
  const { click, user } = open(root + "/mocks/m", (url, method, data) => {
    if (method === "PUT") {
      saved.push(String((data as FormData).get("markdown")));
      return { images: [] };
    }
    return {
      ...mock,
      items: [
        { ...item, form: "explain" },
        { ...item, id: "j", stem: "Choose the intercept" },
      ],
    };
  });
  await user.type(await screen.findByLabelText("Your answer"), "local work");
  await click("Next question");
  expect(screen.queryByLabelText("Your answer")).toBeNull();
  await click("Previous");
  expect(screen.getByLabelText("Your answer")).toHaveValue("local work");
  await waitFor(() => expect(saved.at(-1)).toBe("local work"));
});
it("blocks creation if the preview fails", async () => {
  const { fetch } = open(
    root + "/exam",
    () => null,
    [],
    [],
    Response.json({ detail: "No questions" }, { status: 409 }),
  );
  await screen.findByText(/No questions/);
  expect(screen.getByRole("button", { name: "Start practice exam" })).toBeDisabled();
  expect(
    fetch.mock.calls.some(([u, init]) => u.endsWith("/mocks") && init?.method === "POST"),
  ).toBe(false);
});

it("self-marks a browser exam in place and advances to the next open question", async () => {
  let saved = false;
  const { click } = open(root + "/mocks/m", (url, method, body) => {
    const first = {
      ...attempt,
      grade,
      reveal,
      stage: "revealed",
      mock_id: "m",
      self_mark: saved ? "saved" : "pending",
    };
    if (method === "POST" && url.endsWith("/attempts/a/self-mark")) {
      expect(body).toEqual({ criteria_met: [] });
      saved = true;
      return { ...first, self_mark: "saved" };
    }
    return {
      ...mock,
      submitted_at: mock.now,
      summary: { withheld: true },
      results: [
        first,
        {
          ...first,
          attempt_id: "b",
          self_mark: "pending",
          item: { ...item, id: "j", stem: "Choose the intercept" },
        },
      ],
    };
  });
  await click("Save self-mark");
  expect(await screen.findByText("Choose the intercept")).toBeVisible();
  expect(screen.queryByText(/Total ·/)).toBeNull();
  expect(location.pathname).toBe(root + "/mocks/m");
});
it("takes an unprepared course to materials without opening an exam", async () => {
  const { fetch } = open(
    root + "/exam",
    () => Response.json({ detail: "Prepare course" }, { status: 409 }),
    [],
    [],
    Response.json({ detail: "Prepare course" }, { status: 409 }),
  );
  expect(await screen.findByRole("button", { name: "Open materials" })).toBeVisible();
  expect(screen.queryByRole("button", { name: "Start practice exam" })).toBeNull();
  expect(
    fetch.mock.calls.some(([u, init]) => u.endsWith("/mocks") && init?.method === "POST"),
  ).toBe(false);
});
it("jumps within a long review and focuses the selected question", async () => {
  const { user } = open(root + "/mocks/m", () => ({
    ...mock,
    submitted_at: mock.now,
    summary: { withheld: true },
    results: Array.from({ length: 24 }, (_, i) => ({
      ...attempt,
      item: { ...item, id: String(i), stem: "Problem " + (i + 1) },
      attempt_id: String(i),
      grade,
      reveal,
      stage: "revealed",
      mock_id: "m",
      self_mark: "pending",
    })),
  }));
  const picker = await screen.findByLabelText("Go to question");
  await user.selectOptions(picker, "23");
  expect(await screen.findByText("Problem 24")).toBeVisible();
  expect(screen.getByRole("heading", { name: "Question 24" })).toHaveFocus();
});
