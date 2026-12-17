import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { Item, Concept, Allocation, Entry, Progress } from "./types";
import type { Attempt, Reveal, Grade, Mock } from "./attemptTypes";
import App from "../App";
import { mockLocalApi } from "../shared/testFixtures";

export const cid = "ml-basics";
export const root = "/courses/" + cid;
export const item = {
  id: "i",
  revision: 1,
  family_id: null,
  variant: "standard",
  origin: "past_exam",
  points: 1,
  stem: "Choose the slope",
  choices: [
    { id: "a", text: "Increasing" },
    { id: "b", text: "Decreasing" },
  ],
  form: "mcq",
  subparts: [],
  anchors: [],
  asks_working: false,
  concept_ids: ["c"],
  est_minutes: 3,
} satisfies Item;
export const attempt = {
  course_id: cid,
  assisted: false,
  paper: false,
  attempt_id: "a",
  stage: "issued",
  mode: "new",
  self_mark: "pending",
  correction_allowed: false,
  item,
  help_used: [],
  help: [],
  variant: "standard",
} satisfies Attempt;
export const grade = {
  status: "done",
  outcome: "failed",
  verified: true,
  withheld: false,
  grader: "model",
  verdicts: [],
  score: 0,
  max_score: 1,
  named_error: "Sign inversion",
  error_severity: "major",
  correction_hint: "Check the sign",
  uncertain: false,
  disputed: false,
  dispute_allowed: true,
} satisfies Grade;
export const withheld = {
  status: "done",
  withheld: true,
  dispute_allowed: false,
} satisfies Grade;
export const entry = {
  entry_id: "1",
  kind: "resume",
  mode: "new",
  attempt_ids: ["a"],
  item_ids: ["i"],
  concept_ids: ["c"],
  variant: "standard",
  text: { code: "resume", params: { started: "2026-12-01" } },
  pulled_forward: false,
  est_minutes: 4,
  hide_method_title: true,
} satisfies Entry;
export const allocation = {
  course_id: cid,
  title: "ML",
  minutes: 15,
  ready: true,
  time_available: 15,
  more_available: 0,
  needs_another_problem: [],
  next_action: { kind: "entry", entry_id: "1", beyond_today: false },
  phase: null,
  days_remaining: null,
  planned_minutes: 0,
  spent_today_minutes: 0,
  entries: [],
  messages: [],
  pending: [],
  displaced: [],
  uncovered: [],
} satisfies Allocation;
export const progress = {
  delayed: { checked: 0, passed: 0, answer_seconds: 0 },
  coverage: {
    by_weight: 1,
    touched_weight: 0.6,
    independent_weight: 0.5,
    demonstrated_weight: 0.4,
  },
  calibration: [{ confidence: 4, rated: 5, verified: 4, unverified: 1, full_credit: 2 }],
  self_graded: { passes: 5, verified_passes: 2, unverified_passes: 3 },
  offloading: {
    assisted_attempts: 2,
    attempts_committed: 7,
    solution_or_worked_step_before_attempt: 1,
  },
  concepts: [],
  error_log: [],
} satisfies Progress;
export const reveal = {
  criteria_source: "reference",
  criteria: [{ id: "s", text: "Correct sign", points: 1, required: true }],
  reference_markdown: "Secret solution",
  correct_choice: "b",
  option_explanations: { a: "Sign is wrong", b: "Slope is negative" },
} satisfies Reveal;
export const concept = {
  id: "c",
  title: "Slopes",
  kind: "method",
  weight_basis: "exam",
  delayed_passes: 0,
  facets: [],
  has_lesson: true,
  summary: "Change over time",
  exam_weight: 0.3,
  evidence_state: "untested",
  counts: { attempts: 0, unaided_passes: 0, failures: 0, self_graded_passes: 0 },
  item_count: 1,
  owner_flags: {},
} satisfies Concept;
export const mock = {
  course_id: cid,
  mock_id: "m",
  kind: "mock",
  delivery: "browser",
  timed: true,
  started_at: "2030-01-01T10:00:00Z",
  now: "2030-01-01T10:00:00Z",
  ends_at: "2030-01-01T10:10:00Z",
  items: [item],
  answers: {},
  attempts: { i: "a" },
  state: "open",
} satisfies Mock;
export function submitted(exam: Mock) {
  return {
    ...exam,
    state: "submitted",
    submitted_at: exam.now,
    summary: {
      score: 0,
      max_score: 1,
      verified_score: 0,
      self_graded_score: 0,
      unresolved_items: 0,
      unresolved_item_ids: [],
      agreement: [],
      by_concept: [
        {
          concept_id: "c",
          title: "Slopes",
          items: 1,
          score: 0,
          max_score: 1,
          named_errors: ["Sign inversion"],
        },
      ],
    },
    results: [
      {
        ...attempt,
        item: exam.items[0],
        mode: exam.kind === "sealed" ? "sealed_mock" : "mock",
        mock_id: exam.mock_id,
        stage: "correcting",
        self_mark: "skipped",
        correction_allowed: true,
        grade,
        reveal,
      },
    ],
  } satisfies Mock;
}
export function open(
  path: string,
  handle: (path: string, method: string, body: unknown) => unknown,
  mocks: unknown[] = [],
  worksheets: {
    worksheet_id: string;
    course_id: string;
    plan_date?: string;
    finished_at?: string;
  }[] = [],
  preview: unknown = {
    question_count: 1,
    estimated_minutes: 3,
    minutes: 60,
    needs_confirmation: false,
    open_mock_id: null,
  },
) {
  const base = mockLocalApi();
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    const route = new URL(url, window.location.href).pathname.replace(/^\/api(?=\/)/, "");
    if (["/courses", "/me/learning-profile"].includes(route)) return base(url, init);
    if (route === root + "/study/mocks" && (!init?.method || init.method === "GET"))
      return Response.json({ mocks, reserved_paper: "available" });
    if (route === root + "/study/mocks/preview")
      return preview instanceof Response ? preview.clone() : Response.json(preview);
    if (route === "/study/worksheets") {
      const status = new URL(url, window.location.href).searchParams.get("status");
      return Response.json({
        worksheets: worksheets.filter((w) => !!w.finished_at === (status === "awaiting_review")),
      });
    }
    const data = await handle(
      route.startsWith(root) ? route.slice(root.length) : route,
      init?.method ?? "GET",
      typeof init?.body === "string" ? JSON.parse(init.body) : init?.body,
    );
    if (data instanceof Response) return data;
    if (data === undefined) throw Error("Unexpected " + route);
    return data === null ? new Response(null, { status: 204 }) : Response.json(data);
  });
  vi.stubGlobal("fetch", fetch);
  window.history.replaceState({}, "", path);
  const user = userEvent.setup();
  const view = render(<App />);
  const click = async (name: string | RegExp) =>
    user.click(await screen.findByRole("button", { name }));
  return { user, click, fetch, ...view };
}
