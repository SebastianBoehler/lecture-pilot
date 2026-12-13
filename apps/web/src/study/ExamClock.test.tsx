import { act, renderHook, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { useSeconds } from "./ExamTimer";
import { mock, attempt, submitted, open, root } from "./testStudy";

afterEach(() => {
  vi.useRealTimers();
});
it("subtracts ten minutes only once when the server clock refreshes", () => {
  vi.useFakeTimers();
  const { result, rerender } = renderHook(
    (now: string) => useSeconds({ now, ends_at: "2030-01-01T11:30:00Z" }),
    { initialProps: mock.now },
  );
  expect(result.current).toBe(5400);
  act(() => vi.advanceTimersByTime(600000));
  expect(result.current).toBe(4800);
  rerender("2030-01-01T10:10:00Z");
  expect(result.current).toBe(4800);
});
it("resumes the countdown if the server still has time left", async () => {
  let reads = 0;
  const { fetch } = open(root + "/mocks/m", () => ({
    ...mock,
    now: reads++ ? mock.now : mock.ends_at,
  }));
  await screen.findByRole("timer");
  await waitFor(() => expect(reads).toBeGreaterThan(1), { timeout: 1500 });
  expect(screen.getByRole("timer")).toHaveTextContent("10:00");
  expect(screen.getByLabelText("Increasing")).toBeEnabled();
  expect(fetch.mock.calls.some(([u]) => u.endsWith("/submit"))).toBe(false);
});
it("keeps confidence at expiry, checks the server, and recovers a lost submit response", async () => {
  vi.stubGlobal("confirm", () => true);
  let reads = 0;
  const calls: unknown[] = [];
  const { click, user } = open(root + "/mocks/m", (url, method, body) => {
    if (url.endsWith("/submit")) {
      calls.push(body);
      return Response.json({ detail: "Lost response" }, { status: 503 });
    }
    calls.push(method);
    if (!reads++) return { ...mock, now: "2030-01-01T10:09:58Z" };
    if (reads === 2) return { ...mock, now: mock.ends_at };
    return submitted(mock);
  });
  await click("Submit exam");
  await user.selectOptions(await screen.findByLabelText(/Confidence · 1/), "3");
  await screen.findByText("Exam results", {}, { timeout: 6500 });
  expect(calls).toEqual(["GET", "GET", { confidence: { i: 3 } }, "GET"]);
});
it("refreshes exam conditions at the server gate deadline", async () => {
  const summary = { ...mock, gating: true, exam_conditions_until: "2030-01-01T10:00:01Z" };
  const { fetch } = open(root + "/attempts/a", () => attempt, [summary]);
  await screen.findByText(/Tutor and lessons are paused/);
  summary.gating = false;
  await screen.findByText("Get a hint", {}, { timeout: 3000 });
  expect(fetch.mock.calls.filter(([u]) => u.endsWith("/mocks"))).toHaveLength(2);
});
it("uses the server's submitted result without a second submit at expiry", async () => {
  let reads = 0;
  const { fetch } = open(root + "/mocks/m", () =>
    reads++ ? submitted(mock) : { ...mock, now: mock.ends_at },
  );
  await screen.findByText("Exam results");
  expect(reads).toBe(2);
  expect(fetch.mock.calls.some(([u]) => u.endsWith("/submit"))).toBe(false);
});
