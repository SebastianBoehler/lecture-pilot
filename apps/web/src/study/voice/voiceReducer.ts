// Pure voice call state machine (VOICE-UI-SPEC "Call states"). Transport lives in
// voiceTransport.ts; the hook (useVoiceCall.ts) feeds actions in.
import type { Clock, EndReason, VoiceEvent } from "./voiceTypes";

export type Phase =
  | "idle"
  | "consent"
  | "connecting"
  | "ready"
  | "talking"
  | "thinking"
  | "speaking"
  | "interrupted"
  | "error"
  | "blocked"
  | "ended";
export type Problem =
  | "key"
  | "mic_denied"
  | "no_mic"
  | "lost"
  | "failed"
  | "exam"
  | "activity"
  | "hangup_unconfirmed"
  | "consent"
  | EndReason;
// After a call, every tutor caption is either confirmed as heard or marked interrupted.
export type Caption = {
  itemId: string;
  at: number; // wall-clock ms when first heard: orders captions among text turns
  role: "user" | "assistant";
  order: number;
  text: string;
  final: boolean;
  played?: boolean;
  interrupted?: boolean;
  unavailable?: boolean;
};
export type VoiceState = {
  phase: Phase;
  problem?: Problem;
  detail?: string;
  notice?: string; // provider failure code from the last turn; cleared by the next turn
  consentFor?: string[]; // problem "consent": every unanswered attempt the opt-in covers
  voiceId?: string;
  historyId?: string;
  captions: Caption[];
  cost: number | null;
  clock: { elapsed: number; silent: number; max: number; silence: number; at: number } | null;
  latched: boolean;
};
export type Action =
  | { type: "open" }
  | { type: "cancel" }
  | { type: "connecting" }
  | { type: "connected"; voiceId: string; historyId: string }
  | { type: "event"; event: VoiceEvent; at: number; wall: number }
  | { type: "press"; latched?: boolean; at: number }
  | { type: "release" }
  | { type: "discard" }
  | { type: "stop" }
  | { type: "fail"; problem: Problem; detail?: string; attempts?: string[] }
  | { type: "end"; reason: Problem };

export const initialVoice: VoiceState = {
  phase: "idle",
  captions: [],
  cost: null,
  clock: null,
  latched: false,
};
const LIVE: Phase[] = ["ready", "talking", "thinking", "speaking", "interrupted"];
export const isLive = (phase: Phase) => LIVE.includes(phase);
export const isBusy = (phase: Phase) => phase === "connecting" || isLive(phase);

function clockOf(c: Clock, at: number): VoiceState["clock"] {
  return {
    elapsed: c.elapsed_seconds,
    silent: c.silent_seconds,
    max: c.max_seconds,
    silence: c.silence_seconds,
    at,
  };
}

function merge(captions: Caption[], next: Caption): Caption[] {
  const old = captions.find((c) => c.itemId === next.itemId);
  if (old?.interrupted) return captions; // late deltas after a barge-in are dropped
  const rest = captions.filter((c) => c.itemId !== next.itemId);
  return [...rest, { ...next, at: old?.at ?? next.at }].sort((a, b) => a.order - b.order);
}

/** Unconfirmed tutor speech was not heard in full: it never stays as text. */
function settle(captions: Caption[]): Caption[] {
  return captions.map((c) =>
    c.role === "assistant" && !c.played && !c.interrupted
      ? { ...c, text: "", final: true, interrupted: true }
      : c,
  );
}

function ended(state: VoiceState, reason: EndReason | Problem): VoiceState {
  const base = { ...state, latched: false, captions: settle(state.captions) };
  if (reason === "answer_committed")
    return { ...base, phase: "blocked", problem: "answer_committed" };
  if (reason === "connection_lost") return { ...base, phase: "error", problem: "lost" };
  if (reason === "exam_conditions") return { ...base, phase: "blocked", problem: "exam" };
  if (reason === "attempt_started") return { ...base, phase: "blocked", problem: "activity" };
  return { ...base, phase: "ended", problem: reason };
}

function onEvent(state: VoiceState, event: VoiceEvent, at: number, wall: number): VoiceState {
  switch (event.type) {
    case "ready":
    case "clock":
      return { ...state, clock: clockOf(event, at) };
    case "caption":
      return {
        ...state,
        captions: merge(state.captions, {
          itemId: event.item_id,
          at: wall,
          role: event.role,
          order: event.order,
          text: event.text,
          final: event.final,
          played: event.played,
          interrupted: event.interrupted,
          unavailable: event.unavailable,
        }),
      };
    case "usage":
      return { ...state, cost: event.cost_usd };
    case "notice":
      return { ...state, notice: event.code };
    case "state":
      if (state.phase === "talking" || !isLive(state.phase)) return state;
      return { ...state, phase: event.state };
    case "ended":
      return ended({ ...state, clock: clockOf(event, at) }, event.reason);
    default:
      return state;
  }
}

export function voiceReducer(state: VoiceState, action: Action): VoiceState {
  switch (action.type) {
    case "open":
      return isBusy(state.phase) ? state : { ...initialVoice, phase: "consent" };
    case "cancel":
      return { ...initialVoice };
    case "connecting":
      return { ...initialVoice, phase: "connecting" };
    case "connected":
      if (state.phase !== "connecting") return state; // a late result after cancel
      return { ...state, phase: "ready", ...action };
    case "event":
      return isLive(state.phase) || state.phase === "connecting"
        ? onEvent(state, action.event, action.at, action.wall)
        : state;
    case "press":
      if (!isLive(state.phase) || state.phase === "talking") return state;
      return {
        ...state,
        phase: "talking",
        notice: undefined,
        latched: !!action.latched,
        clock: state.clock && {
          ...state.clock,
          silent: 0,
          at: action.at,
          elapsed: elapsed(state, action.at),
        },
      };
    case "release":
      return state.phase === "talking" ? { ...state, phase: "thinking", latched: false } : state;
    case "discard":
      return state.phase === "talking" ? { ...state, phase: "ready", latched: false } : state;
    case "stop":
      return state.phase === "speaking" || state.phase === "thinking"
        ? { ...state, phase: "interrupted" }
        : state;
    case "fail":
      return {
        ...state,
        phase: action.problem === "activity" || action.problem === "exam" ? "blocked" : "error",
        problem: action.problem,
        detail: action.detail,
        consentFor: action.attempts,
        captions: settle(state.captions),
        latched: false,
      };
    case "end":
      return isBusy(state.phase) ? ended(state, action.reason) : state;
  }
}

export function elapsed(state: VoiceState, now: number) {
  const c = state.clock;
  return c ? c.elapsed + (now - c.at) / 1000 : 0;
}
export function silent(state: VoiceState, now: number) {
  const c = state.clock;
  if (!c || state.phase === "talking") return 0;
  return c.silent + (now - c.at) / 1000;
}
/** The deadline that is due now (the earlier wins), or null. */
export function dueDeadline(state: VoiceState, now: number): "time_limit" | "silence" | null {
  const c = state.clock;
  if (!c || !isLive(state.phase)) return null;
  if (elapsed(state, now) >= c.max) return "time_limit";
  if (silent(state, now) >= c.silence) return "silence";
  return null;
}
export function warning(state: VoiceState, now: number): "minute" | "silence" | null {
  const c = state.clock;
  if (!c || !isLive(state.phase)) return null;
  if (silent(state, now) >= c.silence - 30) return "silence";
  if (elapsed(state, now) >= c.max - 60) return "minute";
  return null;
}
