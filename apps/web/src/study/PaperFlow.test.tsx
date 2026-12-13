import { expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import { mock, attempt, concept, open, root, reveal, grade } from "./testStudy";

it("starts the timed paper only after printing and pressing Start writing", async () => {
  let started = false;
  const { click, user } = open(root + "/exam", (url, method, body) => {
    if (url === "/study/today") return { courses: [] };
    if (url === "/study/mocks")
      expect(body).toEqual({
        timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        kind: "mock",
        delivery: "paper",
        timed: true,
        minutes: 10,
      });
    if (url.endsWith("/start") && method === "POST") started = true;
    return { ...mock, delivery: "paper", ends_at: started ? mock.ends_at : null };
  });
  await user.click(await screen.findByLabelText("Paper"));
  await user.type(screen.getByLabelText("Minutes (optional)"), "10");
  await click("Start mock");
  await screen.findByText("Print exam");
  expect(screen.queryByRole("timer")).toBeNull();
  expect(screen.queryByText("I finished")).toBeNull();
  expect(screen.getAllByRole("listitem")).toHaveLength(6);
  await click("Start writing");
  expect(await screen.findByRole("timer")).toHaveTextContent("10:00");
  expect(screen.getByText("I finished")).toBeVisible();
});
it("requires explicit confirmation before starting a sealed paper outside the window", async () => {
  const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValueOnce(true);
  vi.stubGlobal("confirm", confirm);
  const requests: unknown[] = [];
  const { click } = open(root + "/exam", (url, method, body) => {
    if (url === "/study/today") return { courses: [] };
    if (method === "POST") requests.push(body);
    return mock;
  });
  await click("Start sealed paper");
  expect(requests).toHaveLength(0);
  expect(confirm).toHaveBeenCalledWith(expect.stringMatching(/outside/i));
  await click("Start sealed paper");
  expect(requests).toEqual([
    {
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      kind: "sealed",
      delivery: "browser",
      timed: true,
      outside_window_ok: true,
    },
  ]);
});
it("limits an ordinary mock to selected concepts and controls generated items", async () => {
  const requests: unknown[] = [];
  const { click, user } = open(root + "/exam", (url, method, body) => {
    if (url === "/study/today") return { courses: [] };
    if (url === "/knowledge/concepts") return { concepts: [concept], edges: [] };
    if (method === "POST") requests.push(body);
    return mock;
  });
  await user.click(await screen.findByText("Mock scope"));
  await user.click(await screen.findByLabelText("Slopes"));
  const checkbox = screen.getByLabelText("Include generated questions") as HTMLInputElement;
  await user.click(checkbox);
  const generated = checkbox.checked;
  await click("Start mock");
  expect(requests).toEqual([
    {
      kind: "mock",
      delivery: "browser",
      timed: true,
      timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      concept_ids: ["c"],
      include_generated: generated,
    },
  ]);
});
it("opens the correction for a partly self-graded paper", async () => {
  const a = {
    ...attempt,
    stage: "correcting",
    paper: true,
    mock_id: "m",
    criteria_met: [],
    self_mark: "saved",
    grade: { ...grade, status: "none" },
    reveal,
    correction_allowed: true,
  };
  const { click } = open(root + "/mocks/m", (url) =>
    url.endsWith("/attempts/a")
      ? a
      : { ...mock, delivery: "paper", finished_at: mock.now, results: [a] },
  );
  await click("Correct this answer");
  expect(await screen.findByText("Correct the first faulty step")).toBeVisible();
});
