import { describe, expect, it } from "vitest";
import { dueDeadline, initialVoice, voiceReducer, warning, type Action } from "./voiceReducer";
import type { VoiceEvent } from "./voiceTypes";

const clock = { elapsed_seconds: 0, silent_seconds: 0, max_seconds: 1800, silence_seconds: 180 };
const run = (...actions: Action[]) => actions.reduce(voiceReducer, initialVoice);
const event = (e: VoiceEvent, at = 0, wall = 1): Action => ({ type: "event", event: e, at, wall });
const live: Action[] = [
  { type: "connecting" },
  { type: "connected", voiceId: "v", historyId: "h" },
  event({ n: 1, type: "ready", voice_id: "v", history_id: "h", ...clock }),
];
const caption = (item: string, text: string, final = false, extra = {}): VoiceEvent => ({
  n: 2, type: "caption", item_id: item, role: "assistant", order: 1, text, final, ...extra,
}); // prettier-ignore

describe("voice call states", () => {
  it("goes through push-to-talk, thinking and speaking", () => {
    let s = run(...live);
    expect(s.phase).toBe("ready");
    s = voiceReducer(s, { type: "press", at: 0 });
    expect(s.phase).toBe("talking");
    // A server state while the learner talks does not take the turn away.
    s = voiceReducer(s, event({ n: 3, type: "state", state: "speaking" }));
    expect(s.phase).toBe("talking");
    s = voiceReducer(s, { type: "release" });
    expect(s.phase).toBe("thinking");
    s = voiceReducer(s, event({ n: 4, type: "state", state: "speaking" }));
    expect(s.phase).toBe("speaking");
    s = voiceReducer(s, { type: "stop" });
    expect(s.phase).toBe("interrupted");
  });

  it("ignores a connection that resolves after cancel", () => {
    const s = run({ type: "connecting" }, { type: "cancel" }, live[1]);
    expect(s.phase).toBe("idle");
    expect(s.voiceId).toBeUndefined();
  });

  it("drops a short press without sending a turn", () => {
    const s = run(...live, { type: "press", at: 0 }, { type: "discard" });
    expect(s.phase).toBe("ready");
  });

  it("keeps one caption per item, final once, and empties an interrupted reply", () => {
    let s = run(...live, event(caption("x", "Hel"), 0, 5), event(caption("x", "Hello"), 0, 9));
    expect(s.captions).toHaveLength(1);
    expect(s.captions[0]).toMatchObject({ text: "Hello", at: 5, final: false });
    s = voiceReducer(s, event(caption("x", "Hello there", true)));
    s = voiceReducer(s, event(caption("x", "Hello there", true)));
    expect(s.captions).toHaveLength(1);
    expect(s.captions[0].final).toBe(true);
    s = voiceReducer(s, event(caption("y", "", true, { interrupted: true })));
    s = voiceReducer(s, event(caption("y", "late words")));
    expect(s.captions.find((c) => c.itemId === "y")?.text).toBe("");
  });

  it("maps end reasons to states the learner can act on", () => {
    const end = (reason: string) =>
      run(...live, event({ n: 9, type: "ended", reason, ...clock } as VoiceEvent));
    expect(end("connection_lost")).toMatchObject({ phase: "error", problem: "lost" });
    expect(end("exam_conditions")).toMatchObject({ phase: "blocked", problem: "exam" });
    expect(end("attempt_started")).toMatchObject({ phase: "blocked", problem: "activity" });
    expect(end("silence")).toMatchObject({ phase: "ended", problem: "silence" });
    expect(run({ type: "fail", problem: "key" })).toMatchObject({ phase: "error", problem: "key" });
  });

  it("warns before the limits and reports the earlier deadline", () => {
    const s = run(...live);
    expect(warning(s, 0)).toBeNull();
    expect(warning(s, 151_000)).toBe("silence");
    expect(dueDeadline(s, 179_000)).toBeNull();
    expect(dueDeadline(s, 180_000)).toBe("silence");
    const talking = voiceReducer(s, { type: "press", at: 0 });
    expect(dueDeadline(talking, 600_000)).toBeNull(); // no silence while the learner talks
    expect(dueDeadline(talking, 1_800_000)).toBe("time_limit"); // the cap still holds
  });

  it("blocks on a committed answer and settles unconfirmed tutor speech", () => {
    const heard = caption("a1", "Heard.", true, { played: true });
    const s = run(...live, event(heard), event(caption("a2", "Not heard.", true)), {
      type: "event",
      event: { n: 5, type: "ended", reason: "answer_committed", ...clock },
      at: 0,
      wall: 1,
    });
    expect([s.phase, s.problem]).toEqual(["blocked", "answer_committed"]);
    expect(s.captions.map((c) => [c.text, !!c.interrupted])).toEqual([
      ["Heard.", false],
      ["", true],
    ]);
  });
});
