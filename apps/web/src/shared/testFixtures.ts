import { vi } from "vitest";

import type { Course } from "./types";

const testCourse: Course = {
  id: "ml-basics",
  title: "Machine Learning Basics",
  language: "en",
  exam_date: null,
  daily_minutes: null,
  exam_notes: null,
  material_count: 0,
};

export function mockLocalApi() {
  return vi.fn(async (url: string, _init?: RequestInit) => {
    if (url.endsWith("/courses")) return json([testCourse]);
    if (url.endsWith("/me/learning-profile")) return json(learnerProfilePayload());
    if (url.includes("/study/worksheets?open=true")) return json({ worksheets: [] });
    if (url.includes("/study/today?")) return json({ courses: [], daily_minutes: 0 });
    throw new Error(url);
  });
}
function json(payload: unknown) {
  return { ok: true, status: 200, json: async () => payload };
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
