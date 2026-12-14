import type { Entry, Item, Mode, Facet } from "./types";
export type Answer = {
  markdown?: string;
  choice?: string | null;
  numeric?: string | null;
  ordering?: string[] | null;
  images: string[];
  could_not_start: boolean;
};
export type Draft = Omit<Answer, "images"> & { images: File[] };
export type Reveal = {
  reference_markdown?: string | null;
  worked_solution_markdown?: string | null;
  ordering_solution?: string[] | null;
  criteria: { id: string; text: string; points: number; facet?: Facet | null; required: boolean }[];
  criteria_source: string;
  option_explanations?: Record<string, string> | null;
  correct_choice_text?: string | null;
  correct_choice?: string | null;
  numeric_answer?: number | null;
};
export type Grade = {
  status: "pending" | "done" | "failed" | "none";
  dispute_allowed: boolean;
} & (
  | { withheld: true }
  | {
      withheld: false;
      grader: "deterministic" | "model" | "owner" | null;
      verified: boolean;
      outcome: string | null;
      verdicts: {
        criterion_id: string;
        met: boolean;
        outcome: "met" | "unmet" | "unclear" | "not_elicited";
        basis?: "deterministic" | "quote" | "region" | "judgement" | "owner" | null;
        region?: { image: number; box?: number[] | null } | null;
        quote?: string | null;
      }[];
      score: number | null;
      max_score: number;
      named_error?: string | null;
      error_severity?: "minor" | "major" | "conceptual" | null;
      correction_hint?: string | null;
      uncertain: boolean;
      disputed: boolean;
      error?: string | null;
    }
);
export const levels = ["prompt", "cue", "sibling_worked_example", "worked_step"] as const;
export type HelpLevel = (typeof levels)[number];
export type Help = {
  level: string;
  content_markdown: string;
  source_item_id?: string | null;
  before_commit: boolean;
  at?: string | null;
};
export type Correction = { success: boolean | null; feedback_markdown: string };
export type Attempt = {
  attempt_id: string;
  stage: "issued" | "committed" | "rated" | "revealed" | "graded" | "correcting" | "done";
  item: Item;
  mode: Mode;
  variant: Entry["variant"];
  help: Help[];
  self_mark: "saved" | "pending" | "skipped" | "not_needed";
  course_id: string;
  assisted: boolean;
  paper: boolean;
  mock_id?: string | null;
  worksheet_id?: string | null;
  correction_allowed: boolean;
  worked_help_available?: boolean;
  help_used: string[];
  answer?: Answer | null;
  confidence?: number | null;
  reveal?: Reveal | null;
  grade?: Grade | null;
  correction?: (Correction & { markdown: string; choice?: string | null }) | null;
  issued_at?: string | null;
  committed_at?: string | null;
  criteria_met?: string[] | null;
};
export type Mock = {
  course_id: string;
  mock_id: string;
  kind: "mock" | "sealed";
  started_at?: string | null;
  delivery: "browser" | "paper";
  timed: boolean;
  now: string;
  finished_at?: string | null;
  ends_at: string | null;
  items: Item[];
  answers: Record<string, Answer>;
  attempts: Record<string, string>;
  results?: Attempt[] | null;
  state: "ready" | "open" | "finished" | "submitted";
  summary?:
    | { withheld: true }
    | {
        withheld?: false;
        score: number;
        max_score: number;
        verified_score: number;
        self_graded_score: number;
        unresolved_items: number;
        unresolved_item_ids: string[];
        by_concept: {
          concept_id: string;
          title: string;
          score: number;
          max_score: number;
          items: number;
          named_errors: string[];
        }[];
        agreement: { item_id: string; agree: boolean | null }[];
      }
    | null;
  submitted_at?: string | null;
};
/** What a browser-answered set needs: a mock, or a worksheet answered on screen. */
export type ExamSet = Omit<Mock, "kind" | "mock_id">;
export type WorksheetView = ExamSet & {
  kind: "worksheet";
  worksheet_id: string;
  worked_example_ids: string[];
};
