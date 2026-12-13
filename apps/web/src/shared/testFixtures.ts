import { vi } from "vitest";

import { publishedCanvasViewPayload } from "../canvas/testCanvasFixture";
import { quizAttemptResponse } from "./testQuizAttemptFixture";
import type { Course } from "./types";

const TEST_COURSE_ID = "ml-basics";

const testCourse: Course = {
  id: "ml-basics",
  title: "Machine Learning Basics",
  language: "en",
  exam_date: null,
  daily_minutes: null,
  exam_notes: null,
  material_count: 0,
};

const defaultTutorResponse = {
  message: "Bayes answer from the tutor.",
  canvas_commands: [{ type: "focus_section", section_id: "bayes-formula" }],
  quality_gate: {
    gate_id: "bayes-decision-check",
    status: "needs_evidence",
    reason: "Student has not answered the concrete gate yet.",
    next_prompt: "State how posterior, likelihood, and risk connect.",
  },
  artifacts: [],
  model: "gemini/gemini-3.1-flash-lite",
  created_at: "2026-06-05T20:00:00Z",
};

/** A fetch mock for the local API: one course with three published lessons and a tutor. */
export function mockLocalApi({
  tutorResponse = defaultTutorResponse,
  published = true,
}: {
  tutorResponse?: Record<string, unknown>;
  published?: boolean;
} = {}) {
  return vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/courses")) return json([testCourse]);
    if (url.endsWith("/learner-state")) return json(emptyLearnerState(url));
    if (/\/courses\/[^/]+\/lectures$/.test(url)) return json(lectureListPayload(published));
    if (url.endsWith("/review-queue")) return json(emptyReviewQueue(url));
    if (url.includes("/analytics/quiz-answer")) return json(quizAttemptResponse(init));
    if (url.endsWith("/me/learning-profile")) return json(learnerProfilePayload());
    if (url.endsWith("/visits")) return json({ new_lecture_ids: [] });
    if (url.endsWith("/annotations")) return json([]);
    if (url.includes("/canvas")) return json(publishedCanvasViewPayload(...canvasIds(url)));
    if (url.includes("/agent/turn")) return json(tutorResponse);
    return json({});
  });
}

function lectureListPayload(published: boolean) {
  return [
    ["lecture-01", "Introduction and Learning Setup", "2026-05-06"],
    ["lecture-02", "Linear Models and Generalization", "2026-05-13"],
    ["lecture-03", "Bayesian Decision Theory", "2026-06-04"],
  ].map(([id, title, date]) => ({ lecture: { id, title, date }, content_ready: published }));
}

function json(payload: unknown) {
  return { ok: true, status: 200, json: async () => payload };
}

function canvasIds(url: string): [string, string] {
  const match = url.match(/courses\/([^/]+)\/lectures\/([^/]+)\/canvas/);
  return [match?.[1] ?? TEST_COURSE_ID, match?.[2] ?? "lecture-03"];
}

function emptyReviewQueue(url: string) {
  return {
    course_id: url.match(/courses\/([^/]+)\/review-queue$/)?.[1] ?? TEST_COURSE_ID,
    items: [],
    upcoming: [],
  };
}

function learnerProfilePayload() {
  return {
    onboarding_completed: true,
    personalization_setup_completed: true,
    learning_goal: "exam_preparation",
    preferences: {},
    global_notes: "",
    global_files: [],
    courses: [],
  };
}

function emptyLearnerState(url: string) {
  return {
    course_id: url.match(/courses\/([^/]+)/)?.[1] ?? TEST_COURSE_ID,
    lecture_id: url.match(/lectures\/([^/]+)/)?.[1] ?? "lecture-03",
    publication_version: 1,
    gate_statuses: {},
    quiz_states: {},
    active_session_goal: null,
    pending_check: null,
    due_gate_reviews: [],
    goal_evidence: [],
  };
}
