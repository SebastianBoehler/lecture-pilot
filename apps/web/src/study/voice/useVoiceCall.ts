// A live voice call's lifecycle: connect, push-to-talk, barge-in, deadlines and hang-up.
// Owned by the session dock (Session.tsx) above the keyed Tutor, so it survives an
// authorized lesson change. Canvas commands go to `onCommand` with a real ack.
// The talk hold (its owner and the Space listeners) lives here too, so a dock layout change
// that remounts the controls keeps a Space hold; a pointer hold is cancelled and muted.
// Every local teardown hangs up on the server. Each connection has a generation: events,
// losses and failures from an older one are ignored.
import { useCallback, useEffect, useLayoutEffect, useReducer, useRef, useState } from "react";
import { usePushToTalkKeys, type Owner } from "./usePushToTalkKeys";
import type { Ack } from "../view/useCanvasCommands";
import { dueDeadline, initialVoice, isLive, voiceReducer, type Problem } from "./voiceReducer";
import { acknowledge, connect, hangUp, turn, VoiceFailure } from "./voiceTransport";
import type { CallRequest, Connection } from "./voiceTransport";
import type { CanvasCommand, VoiceEvent } from "./voiceTypes";

export type VoiceRequest = CallRequest;
type Options = {
  onCommand: (command: CanvasCommand, ack: Ack) => void;
  onConnected?: (call: { historyId: string }) => void;
};

export function useVoiceCall({ onCommand, onConnected }: Options) {
  const [state, dispatch] = useReducer(voiceReducer, initialVoice);
  const [now, setNow] = useState(() => performance.now());
  const connection = useRef<Connection | null>(null);
  const abort = useRef<AbortController | null>(null);
  const course = useRef("");
  const unmuteOnReply = useRef(false);
  const phase = useRef(state.phase);
  const owner = useRef<Owner>(null); // who holds the mic open: survives a controls remount
  const generation = useRef(0); // bumped by every teardown
  const handlers = useRef({ onCommand, onConnected });
  useLayoutEffect(() => {
    phase.current = state.phase;
    handlers.current = { onCommand, onConnected };
    if (state.phase !== "talking") owner.current = null;
  });

  /** Drops the local connection and hangs up on the server (the returned promise). */
  const teardown = useCallback(() => {
    generation.current += 1;
    abort.current?.abort();
    abort.current = null;
    const open = connection.current;
    connection.current = null;
    open?.close();
    return open ? hangUp(course.current, open.voiceId) : Promise.resolve();
  }, []);
  const drop = useCallback(() => void teardown().catch(() => undefined), [teardown]);

  const end = useCallback(
    (reason: Problem = "hangup") => {
      const hung = teardown();
      const mine = generation.current;
      dispatch({ type: "end", reason });
      void hung.catch(() => {
        if (mine === generation.current) dispatch({ type: "fail", problem: "hangup_unconfirmed" });
      });
    },
    [teardown],
  );

  const onEvent = useCallback(
    (event: VoiceEvent) => {
      const open = connection.current;
      dispatch({ type: "event", event, at: performance.now(), wall: Date.now() });
      if (event.type === "canvas" && open) {
        const command = event.command;
        handlers.current.onCommand(command, (status) =>
          acknowledge(course.current, open.voiceId, command.id, status),
        );
      }
      if (event.type === "state" && event.state === "thinking" && unmuteOnReply.current) {
        unmuteOnReply.current = false;
        open?.setPlayback(true);
      }
      if (event.type === "ended") drop();
    },
    [drop],
  );

  const start = useCallback(
    (cid: string, request: VoiceRequest) => {
      drop();
      course.current = cid;
      const controller = new AbortController();
      abort.current = controller;
      const mine = generation.current;
      const current = () => mine === generation.current;
      dispatch({ type: "connecting" });
      const lost = () => {
        if (current() && connection.current && isLive(phase.current)) {
          drop();
          dispatch({ type: "fail", problem: "lost" });
        }
      };
      const relay = (event: VoiceEvent) => current() && onEvent(event);
      connect(cid, request, controller.signal, relay, lost).then(
        (open) => {
          if (controller.signal.aborted || !current()) {
            open.close();
            void hangUp(cid, open.voiceId).catch(() => undefined);
            return;
          }
          connection.current = open;
          dispatch({
            type: "connected",
            voiceId: open.voiceId,
            historyId: open.historyId,
          });
          handlers.current.onConnected?.(open);
        },
        (error) => {
          if (controller.signal.aborted) return;
          const failure = error instanceof VoiceFailure ? error : null;
          dispatch({
            type: "fail",
            problem: failure?.problem ?? "failed",
            detail: error?.message,
            attempts: failure?.attempts,
          });
        },
      );
    },
    [onEvent, drop],
  );

  const control = useCallback(
    (action: "down" | "up" | "cancel" | "stop") => {
      const open = connection.current;
      if (!open) return;
      const mine = generation.current;
      turn(course.current, open.voiceId, action).catch((error) => {
        if (mine !== generation.current) return; // a result for a call already gone
        drop();
        const problem = error instanceof VoiceFailure ? error.problem : "lost";
        if (problem === "lost") dispatch({ type: "fail", problem });
        else dispatch({ type: "end", reason: problem });
      });
    },
    [drop],
  );

  const press = useCallback(
    (latched = false) => {
      const open = connection.current;
      if (!open || !isLive(phase.current) || phase.current === "talking") return;
      open.setPlayback(false); // barge-in: silence first, the server cancels the reply
      open.setMic(true);
      dispatch({ type: "press", latched, at: performance.now() });
      control("down");
    },
    [control],
  );
  const release = useCallback(() => {
    if (phase.current !== "talking") return; // a late or second release never submits
    connection.current?.setMic(false);
    unmuteOnReply.current = true;
    dispatch({ type: "release" });
    control("up");
  }, [control]);
  const discard = useCallback(() => {
    owner.current = null;
    if (phase.current !== "talking") return;
    connection.current?.setMic(false);
    dispatch({ type: "discard" });
    control("cancel");
  }, [control]);
  const stop = useCallback(() => {
    connection.current?.setPlayback(false);
    unmuteOnReply.current = true;
    dispatch({ type: "stop" });
    control("stop");
  }, [control]);

  useEffect(() => {
    if (!isLive(state.phase)) return;
    const timer = window.setInterval(() => setNow(performance.now()), 1_000);
    return () => window.clearInterval(timer);
  }, [state.phase]);
  useEffect(() => {
    const due = dueDeadline(state, now);
    if (due) end(due); // stop locally even if the server's close is late
  }, [now, state, end]);
  useEffect(() => {
    const hidden = () => document.visibilityState === "hidden" && discard();
    window.addEventListener("blur", discard);
    document.addEventListener("visibilitychange", hidden);
    return () => {
      window.removeEventListener("blur", discard);
      document.removeEventListener("visibilitychange", hidden);
    };
  }, [discard]);
  useEffect(() => () => end(), [end]);
  const keys = useRef({ press: () => press(), release, discard });
  useLayoutEffect(() => {
    keys.current = { press: () => press(), release, discard };
  });
  usePushToTalkKeys(state.phase, owner, keys);
  /** The talk button unmounted: a pointer hold cannot end there any more. */
  const dropPointerHold = useCallback(() => {
    if (owner.current === "pointer") discard();
  }, [discard]);
  const holder = useCallback(() => owner.current, []);
  /** Opens the mic for the talk button: a pointer hold or an Enter/Space click latch. */
  const grab = useCallback(
    (kind: "pointer" | "latch") => {
      if (owner.current) return;
      owner.current = kind;
      press(kind === "latch");
    },
    [press],
  );

  return {
    state,
    now,
    holder,
    grab,
    dropPointerHold,
    open: () => dispatch({ type: "open" }),
    cancel: () => {
      drop();
      dispatch({ type: "cancel" });
    },
    start,
    press,
    release,
    discard,
    stop,
    end,
  };
}
export type VoiceCall = ReturnType<typeof useVoiceCall>;
