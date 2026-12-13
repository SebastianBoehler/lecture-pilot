export type Anchor = {
  material_digest: string;
  page: number;
  page_end?: number | null;
  path?: string;
  excerpt?: string;
};
export type Choice = { id: string; text: string };
export type Item = {
  id: string;
  revision: number;
  family_id: string;
  concept_ids: string[];
  form: "free_response" | "derivation" | "numeric" | "mcq" | "ordering" | "recall" | "explain";
  origin: "past_exam" | "exercise_sheet" | "generated";
  stem: string;
  choices: Choice[];
  subparts: { label: string; stem: string; points?: number | null }[];
  points: number | null;
  est_minutes: number;
  anchors: Anchor[];
};
export type Evidence =
  | "untested"
  | "needs_work"
  | "supported"
  | "independent_once"
  | "demonstrated_after_delay"
  | "relearning";
export type Concept = {
  id: string;
  title: string;
  summary: string;
  kind: string;
  exam_weight: number;
  weight_basis: string;
  evidence_state: Evidence;
  counts: { attempts: number; unaided_passes: number; failures: number };
  last_attempt_at?: string | null;
  next_due_at?: string | null;
  item_count: number;
  has_lesson: boolean;
  owner_flags: { not_examined?: boolean };
};
export type Graph = {
  concepts: Concept[];
  edges: { from: string; to: string; kind: "prerequisite" | "confusable" }[];
};
export type Bank = {
  items: {
    item: Item;
    status: string;
    origin: string;
    form: string;
    est_minutes: number;
    evidence_state: Evidence;
  }[];
};
export type Lesson =
  | { concept_id: string; markdown: string; generated_at: string; sources: Anchor[] }
  | { status: "generating" };
export type Mode = "new" | "placement" | "review" | "probe" | "mixed";
export type Entry = {
  entry_id: string;
  kind: Mode | "lesson" | "mock" | "sealed_mock" | "resume";
  item_id?: string;
  concept_id?: string;
  attempt_id?: string;
  est_minutes: number;
  reason: string;
};
export type Allocation = {
  course_id: string;
  title: string;
  minutes: number;
  days_remaining?: number | null;
  exam_date?: string;
  phase: string;
  entries: Entry[];
  messages: string[];
  displaced: Pick<Entry, "kind" | "reason" | "item_id" | "concept_id">[];
  uncovered: { concept_id: string; title: string; exam_weight: number }[];
};
export type Plan = { date: string; total_minutes: number; courses: Allocation[] };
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
  role: (typeof roles)[number];
  role_source: "model" | "owner";
  pairs_with?: string | null;
  sealed: boolean;
  seal_decision_pending: boolean;
  page_count: number;
  pages_extracted: number;
  status: "pending" | "extracting" | "ready" | "failed";
  error?: string | null;
};
export type Ingestion = {
  state: "idle" | "running" | "done" | "failed" | "partial";
  steps: { name: string; state: string; done: number; total: number; error?: string }[];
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
  coverage: { by_weight: number; demonstrated_weight: number; touched_weight: number };
  calibration: { confidence: number; attempts: number; full_credit: number }[];
  offloading: {
    help_before_commit: number;
    solution_opened_before_attempt: number;
    attempts: number;
  };
  error_log: {
    attempt_id: string;
    item_id: string;
    concept_id: string;
    named_error: string;
    severity: string;
    at: string;
  }[];
  concepts: Concept[];
};

export type ShadowReport = {
  log_loss: Record<"fsrs" | "elo", number | null>;
  predictions: {
    model: "fsrs" | "elo";
    attempt_id: string;
    key: string;
    ts: string;
    p: number;
    outcome: 0 | 1;
  }[];
};
