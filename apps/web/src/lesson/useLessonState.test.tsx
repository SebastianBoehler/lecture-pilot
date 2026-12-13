import { act, renderHook, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LearnerLessonState } from "./learnerLessonStateTypes";
import { useLessonState } from "./useLessonState";

afterEach(() => vi.unstubAllGlobals());

describe("useLessonState", () => {
  it("clears prior lesson data while a different lesson hydrates", async () => {
    let resolveSecond: ((response: Response) => void) | undefined;
    vi.stubGlobal(
      "fetch",
      vi.fn((url: string) => {
        if (url.includes("lecture-b")) {
          return new Promise<Response>((resolve) => {
            resolveSecond = resolve;
          });
        }
        return Promise.resolve(response("Goal for A"));
      }),
    );
    const { result, rerender } = renderHook(
      ({ lectureId }) => useLessonState({ courseId: "course-a", lectureId, enabled: true }),
      { initialProps: { lectureId: "lecture-a" } },
    );

    await waitFor(() => expect(result.current.state?.active_session_goal).toBe("Goal for A"));
    rerender({ lectureId: "lecture-b" });

    await waitFor(() => expect(result.current.loading).toBe(true));
    expect(result.current.state).toBeNull();
    await act(async () => resolveSecond?.(stateResponse(lessonState(null, {}, "lecture-b"))));
  });

  it.each([
    ["failure", "needs_evidence", pendingCheck("repair-check")],
    ["completion", "passed", null],
  ] as const)(
    "rehydrates server-owned state after delayed-review %s",
    async (_, status, pending) => {
      let state = lessonState("Before", {
        pending_check: pendingCheck("old-check"),
        due_gate_reviews: [dueReview("old-check")],
      });
      vi.stubGlobal(
        "fetch",
        vi.fn(() => Promise.resolve(stateResponse(state))),
      );
      const { result } = renderHook(() =>
        useLessonState({
          courseId: "course-a",
          lectureId: "lecture-a",
          enabled: true,
        }),
      );
      await waitFor(() => expect(result.current.state?.active_session_goal).toBe("Before"));
      state = lessonState("After", {
        gate_statuses: { "old-check": status },
        pending_check: pending,
        due_gate_reviews: [],
      });

      await act(async () => {
        await result.current.applyTutorResult(tutorResult());
      });

      expect(result.current.state).toEqual(state);
    },
  );

  it.each(["tutor", "quiz"] as const)(
    "%s submission before initial hydration preserves the authoritative snapshot",
    async (operation) => {
      let resolveInitial: ((response: Response) => void) | undefined;
      const durable = lessonState("Durable goal", {
        gate_statuses: { gate: "passed" },
        quiz_states: {
          quiz: {
            selected_index: 1,
            correct: true,
            publication_version: 1,
            attempt_index: 1,
            first_attempt_correct: true,
            latest_outcome: "correct",
            correction_state: "not_needed",
          },
        },
        due_gate_reviews: [dueReview("gate")],
      });
      let reads = 0;
      vi.stubGlobal(
        "fetch",
        vi.fn(() => {
          reads += 1;
          if (reads === 1) {
            return new Promise<Response>((resolve) => {
              resolveInitial = resolve;
            });
          }
          return Promise.resolve(stateResponse(durable));
        }),
      );
      const { result } = renderHook(() =>
        useLessonState({
          courseId: "course-a",
          lectureId: "lecture-a",
          enabled: true,
        }),
      );
      await waitFor(() => expect(result.current.loading).toBe(true));

      await act(async () => {
        if (operation === "tutor") await result.current.applyTutorResult(tutorResult());
        else await result.current.applyQuizResult(quizResult());
      });
      expect(result.current.state).toEqual(durable);

      await act(async () => resolveInitial?.(stateResponse(lessonState("Stale"))));
      expect(result.current.state).toEqual(durable);
    },
  );

  it.each(["tutor", "quiz"] as const)(
    "late A %s result cannot cancel lesson B hydration",
    async (operation) => {
      let resolveLessonB: ((response: Response) => void) | undefined;
      vi.stubGlobal(
        "fetch",
        vi.fn((url: string) => {
          if (url.includes("lecture-b")) {
            return new Promise<Response>((resolve) => {
              resolveLessonB = resolve;
            });
          }
          return Promise.resolve(stateResponse(lessonState("Lesson A", {}, "lecture-a")));
        }),
      );
      const { result, rerender } = renderHook(
        ({ lectureId }) =>
          useLessonState({
            courseId: "course-a",
            lectureId,
            enabled: true,
          }),
        { initialProps: { lectureId: "lecture-a" } },
      );
      await waitFor(() => expect(result.current.state?.active_session_goal).toBe("Lesson A"));
      const staleMutation =
        operation === "tutor"
          ? result.current.applyTutorResult.bind(null, tutorResult())
          : result.current.applyQuizResult.bind(null, quizResult());

      const lectureB = "lecture-b";
      rerender({ lectureId: lectureB });
      await waitFor(() => expect(result.current.loading).toBe(true));
      await act(async () => staleMutation());
      await act(async () => resolveLessonB?.(stateResponse(lessonState("Lesson B", {}, lectureB))));

      await waitFor(() => expect(result.current.state?.active_session_goal).toBe("Lesson B"));
    },
  );
});

function response(goal: string | null) {
  return stateResponse(lessonState(goal));
}

function lessonState(
  goal: string | null,
  overrides: Partial<LearnerLessonState> = {},
  lectureId = "lecture-a",
): LearnerLessonState {
  return {
    course_id: "course-a",
    lecture_id: lectureId,
    publication_version: 1,
    gate_statuses: {},
    quiz_states: {},
    active_session_goal: goal,
    pending_check: null,
    due_gate_reviews: [],
    ...overrides,
  };
}

function stateResponse(state: LearnerLessonState) {
  return new Response(JSON.stringify(state), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function tutorResult() {
  return {
    session_goal: "Model result is not authority",
    quality_gate: { gate_id: "gate", status: "passed" as const },
  };
}

function quizResult() {
  return {
    block_id: "quiz",
    selected_index: 1,
    correct: true,
    publication_version: 1,
    attempt_index: 1,
    first_attempt_correct: true,
    latest_outcome: "correct" as const,
    correction_state: "not_needed" as const,
    feedback: "Correct.",
  };
}

function pendingCheck(gateId: string) {
  return {
    gate_id: gateId,
    gate_revision: "revision-1",
    prompt: "Try the changed case.",
    task_id: "delayed-transfer",
    issued_at: "2026-09-06T12:00:00Z",
    stage: "delayed_transfer" as const,
    focus_required: true,
    bank_exhausted: false,
    assistance_level: "none" as const,
    kind: "delayed_transfer" as const,
  };
}

function dueReview(gateId: string) {
  return {
    gate_id: gateId,
    gate_revision: "revision-1",
    due_at: "2026-08-08T10:00:00+00:00",
  };
}
