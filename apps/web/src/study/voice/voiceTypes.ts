// Wire shapes of the voice call (docs/voice.md) and of canvas commands (text and voice).
import type { PlotNode, PlotParameters } from "../plotTree";

type Command<T extends string, P> = { id: string; seq: number; type: T; payload: P };
export type CanvasCommand =
  | Command<"focus", { concept_id: string; revision: string; target: string; title: string }>
  | Command<
      "highlight",
      {
        concept_id: string;
        revision: string;
        block_id: string;
        title: string;
        quote: string;
        occurrence: number;
      }
    >
  | Command<
      "open_page",
      {
        material_digest: string;
        page: number;
        path: string;
        page_count: number;
        has_image: boolean;
      }
    >
  | Command<
      "show_plot",
      {
        expression: string;
        tree: PlotNode;
        parameters: PlotParameters;
        x_min: number;
        x_max: number;
        title: string | null;
        x_label: string | null;
        y_label: string | null;
      }
    >
  | Command<"open_lesson", { concept_id: string; revision: string; title: string }>;

export type Clock = {
  elapsed_seconds: number;
  silent_seconds: number;
  max_seconds: number;
  silence_seconds: number;
};
export type EndReason =
  | "hangup"
  | "replaced"
  | "time_limit"
  | "silence"
  | "connection_lost"
  | "exam_conditions"
  | "answer_committed"
  | "attempt_started";

export type VoiceEvent = { n: number } & (
  | ({ type: "ready"; voice_id: string; history_id: string } & Clock)
  | {
      type: "caption";
      item_id: string;
      role: "user" | "assistant";
      order: number;
      text: string;
      final: boolean;
      played?: boolean; // the audio was confirmed as heard in full
      interrupted?: boolean;
      unavailable?: boolean;
    }
  | { type: "state"; state: "thinking" | "speaking" | "ready" | "interrupted" }
  | { type: "canvas"; command: CanvasCommand }
  | { type: "activity"; tool: string; ok: boolean }
  | { type: "usage"; cost_usd: number | null }
  | ({ type: "clock" } & Clock)
  | { type: "notice"; code: string }
  | ({ type: "ended"; reason: EndReason } & Clock)
);
