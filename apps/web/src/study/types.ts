import type { PlanNote } from "../i18n/planNotes";
export type Anchor = {
  material_digest: string;
  page: number;
  page_end?: number | null;
  path?: string | null;
  excerpt?: string;
};
export type Choice = { id: string; text: string };
export type Item = {
  id: string;
  revision: number;
  family_id: string | null;
  variant: Entry["variant"];
  ordering_steps?: Choice[] | null;
  concept_ids: string[];
  form: "free_response" | "derivation" | "numeric" | "mcq" | "ordering" | "recall" | "explain";
  origin: "past_exam" | "exercise_sheet" | "generated";
  stem: string;
  choices: Choice[];
  subparts: { label: string; stem: string; points?: number | null }[];
  points: number | null;
  est_minutes: number;
  anchors: Anchor[];
  final_answer?: "number" | "expression" | null;
  asks_working: boolean;
};
export type Evidence =
  | "untested"
  | "needs_work"
  | "supported"
  | "independent_once"
  | "demonstrated_after_delay"
  | "relearning";
export type Facet = "recall" | "explain" | "apply" | "transfer" | "discriminate" | "unknown";
export type Concept = {
  area_id?: string | null;
  delayed_passes: number;
  facets: { facet: Facet; state: Evidence; delayed_passes: number; observations: number }[];
  id: string;
  title: string;
  summary: string;
  kind: string;
  exam_weight: number;
  weight_basis: string;
  evidence_state: Evidence;
  counts: {
    attempts: number;
    unaided_passes: number;
    failures: number;
    self_graded_passes: number;
  };
  last_attempt_at?: string | null;
  next_due_at?: string | null;
  item_count: number;
  has_lesson: boolean;
  owner_flags: { not_examined?: boolean; relevance?: Relevance };
};
// The learner's call on how likely a topic is examined; it scales the plan's weight.
export type Relevance = "core" | "normal" | "unlikely" | "skip";
export type Graph = {
  concepts: Concept[];
  edges: { from: string; to: string; kind: "prerequisite" | "confusable" }[];
};
export type Bank = {
  items: {
    item: Item;
    status: "active" | "flagged" | "quarantined";
    reserved: boolean;
    origin: string;
    form: string;
    est_minutes: number;
    evidence_state: Evidence;
  }[];
};
export type Lesson =
  | { concept_id: string; markdown: string; generated_at: string; sources: Anchor[] }
  | { status: "generating" };
export type Mode =
  | "new"
  | "placement"
  | "review"
  | "probe"
  | "mixed"
  | "lesson"
  | "mock"
  | "sealed_mock"
  | "worksheet";
export type Entry = {
  entry_id: string;
  stage?: "rate_confidence" | "reveal" | "self_mark" | "correct" | null;
  item_id?: string | null;
  kind:
    | "reentry"
    | "resume"
    | "review"
    | "learn"
    | "lesson"
    | "probe"
    | "mixed"
    | "placement"
    | "mock"
    | "sealed_mock"
    | "error_review";
  mode?: Mode | null;
  mock_id?: string | null;
  worksheet_id?: string | null;
  item_ids: string[];
  concept_ids: string[];
  attempt_ids: string[];
  worked_example_item_id?: string | null;
  est_minutes: number;
  hide_method_title: boolean;
  variant: "standard" | "without_choices";
  text: PlanNote;
  check_phase?: "mastery" | "maintenance" | null;
  mastery_step?: number | null;
  pulled_forward: boolean;
  attempt_id?: string | null;
  due_on?: string | null;
  overdue_days?: number | null;
};
export type Allocation = {
  open_worksheet_id?: string | null;
  review_mock_ids?: string[];
  course_id: string;
  title: string;
  ready: boolean;
  exam_date?: string | null;
  planned_minutes: number;
  spent_today_minutes: number;
  minutes: number;
  days_remaining: number | null;
  phase:
    | "placement"
    | "acquisition"
    | "consolidation"
    | "endgame"
    | "final_day"
    | "steady"
    | "none"
    | null;
  entries: Entry[];
  pending: Entry[];
  time_available: number;
  time_basis?: "pinned" | "learned" | "default" | "closed" | "empty" | null;
  next_action: {
    kind: "entry" | "attempt" | "setup" | "set";
    entry_id?: string;
    attempt_id?: string;
    mock_id?: string;
    worksheet_id?: string;
    setup?: "build_knowledge";
    beyond_today: boolean;
  } | null;
  waiting?: {
    code:
      | "waiting_for_sleep"
      | "next_check"
      | "needs_problems"
      | "exam_today"
      | "exam_passed"
      | "all_done"
      | "paused";
    until?: string;
    on?: string;
  } | null;
  more_available: number;
  reentry?: { days_away: number; concept_ids: string[]; remaining: string[] } | null;
  deadline_risk?: {
    needed_minutes: number;
    capacity_minutes: number;
    unavoidable?: boolean;
    proposal: {
      kind: "add_minutes" | "deprioritise";
      minutes_per_day?: number;
      concept_ids: string[];
      accept: { method: "POST"; path: string; body: Record<string, unknown> };
    };
  } | null;
  needs_another_problem: { concept_id: string; family_id: string; reason: PlanNote }[];
  messages: PlanNote[];
  displaced: { entry: Entry; reason: PlanNote }[];
  uncovered: {
    concept_id: string;
    title: string;
    exam_weight: number;
    reason: PlanNote;
    at_risk: boolean;
    state: string;
  }[];
};
export type Plan = {
  date: string;
  total_minutes: number;
  generated_at: string;
  timezone: string;

  courses: Allocation[];
};
export const roles = [
  "slides",
  "script",
  "notes",
  "exercise_sheet",
  "solution",
  "past_exam",
  "past_exam_solution",
  "formula_sheet",
  "other",
] as const;
export type Material = {
  path: string;
  kind: string;
  role: (typeof roles)[number] | null;
  role_source: "model" | "owner" | null;
  pairs_with?: string | null;
  sealed: boolean;
  seal_decision_pending: boolean;
  page_count: number;
  pages_extracted: number;
  status: "pending" | "extracting" | "ready" | "failed";
  error?: string | null;
};
export type Ingestion = {
  error?: string | null;
  stale?: boolean;
  seal_decision_pending?: boolean;
  state: "idle" | "running" | "done" | "failed" | "partial" | "interrupted";
  steps: { name: string; state: string; done: number; total: number | null; error?: string }[];
  files: Material[];
  counts: {
    concepts: number;
    items_authentic: number;
    items_generated: number;
    items_hidden: number;
  };
  cost_usd_estimate: number | null;
  warnings: string[];
};
export type Progress = {
  delayed: { checked: number; passed: number; answer_seconds: number };
  coverage: {
    by_weight: number;
    independent_weight: number;
    demonstrated_weight: number;
    touched_weight: number;
  };
  calibration: {
    confidence: number;
    rated: number;
    verified: number;
    unverified: number;
    full_credit: number;
  }[];
  self_graded: { passes: number; verified_passes: number; unverified_passes: number };
  offloading: {
    assisted_attempts: number;
    solution_or_worked_step_before_attempt: number;
    attempts_committed: number;
  };
  error_log: ({ attempt_id: string } & (
    | { withheld: true }
    | {
        withheld?: false;
        item_id: string;
        concept_ids: string[];
        corrected: boolean | null;
        verified: boolean;
        named_error: string;
        error_severity: "minor" | "major" | "conceptual" | null;
        ts: string;
      }
  ))[];
  concepts: Concept[];
};

export type ShadowReport = {
  log_loss: Record<"fsrs" | "elo", number | null>;
  predictions: ({
    model: "fsrs" | "elo";
    attempt_id: string;
    key: string;
    ts: string;
    p: number;
  } & ({ withheld: true } | { withheld?: false; outcome: 0 | 1 }))[];
};
