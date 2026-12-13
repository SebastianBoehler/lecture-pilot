import type { Item, Mode } from "./types";
export type Answer = {
  markdown?: string;
  choice?: string;
  numeric?: string;
  ordering?: string[];
  images: string[];
  could_not_start: boolean;
};
export type Draft = Omit<Answer, "images"> & { images: File[] };
export type Reveal = {
  reference_markdown?: string;
  criteria: { id: string; text: string; points: number }[];
  criteria_source: string;
  option_explanations?: Record<string, string>;
  correct_choice?: string;
  numeric_answer?: number;
};
export type Grade = {
  status: "pending" | "done" | "failed";
  grader: "deterministic" | "model" | "owner";
  verdicts: { criterion_id: string; met: boolean; quote?: string }[];
  score: number;
  max_score: number;
  named_error?: string;
  error_severity?: "minor" | "major" | "conceptual";
  correction_hint?: string;
  uncertain: boolean;
  disputed: boolean;
  error?: string;
};
export const levels = ["prompt", "cue", "sibling_worked_example", "worked_step"] as const;
export type HelpLevel = (typeof levels)[number];
export type Help = { level: HelpLevel; content_markdown: string; source_item_id?: string };
export type Correction = { success: boolean; feedback_markdown: string };
export type Attempt = {
  attempt_id: string;
  stage: "issued" | "committed" | "rated" | "revealed" | "graded" | "correcting" | "done";
  item: Item;
  mode: Mode | "mock" | "sealed_mock";
  help_used: string[];
  answer?: Answer;
  confidence?: number;
  reveal?: Reveal;
  grade?: Grade;
  correction?: { markdown: string; success?: boolean; feedback_markdown?: string };
  criteria_met?: string[];
};
export type Mock = {
  mock_id: string;
  kind: "mock" | "sealed";
  started_at: string;
  ends_at: string;
  items: Item[];
  answers: Record<string, Answer>;
  results?: Attempt[];
  submitted_at?: string | null;
};
