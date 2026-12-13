import { expect, it, vi } from "vitest";
import { listPracticeAttempts, savePracticeAttempt } from "./practiceAttemptApi";

it("sends the snapshot and preserves the retry identifier", async () => {
  const fetcher = vi.fn(
    async () => new Response(JSON.stringify({ id: "attempt" }), { status: 200 }),
  );
  vi.stubGlobal("fetch", fetcher);
  const submission = { id: "attempt", answers: { q: { text: "My answer" } } };
  await savePracticeAttempt("course", "exam", submission);
  const [url, init] = fetcher.mock.calls[0] as unknown as [string, RequestInit];
  expect(url).toContain("/courses/course/practice-exams/exam/attempts");
  expect(JSON.parse(String(init.body))).toEqual(submission);
});

it("surfaces server errors without reporting an empty history", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(
      async () =>
        new Response(JSON.stringify({ detail: "Student access is required." }), { status: 403 }),
    ),
  );
  await expect(listPracticeAttempts("course", "exam")).rejects.toThrow(
    "Student access is required.",
  );
});
