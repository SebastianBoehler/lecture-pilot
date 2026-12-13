// A live voice call's lifecycle: connect, push-to-talk, barge-in, deadlines and hang-up.
// Owned by the session dock (Session.tsx) above the keyed Tutor, so it survives an
// authorized lesson change. Canvas commands go to `onCommand` with a real ack.
import { useCallback, useEffect, useLayoutEffect, useReducer, useRef, useState } from "react";
import type { Ack } from "../view/useCanvasCommands";
import { dueDeadline, initialVoice, isLive, voiceReducer, type Problem } from "./voiceReducer";
import {
  acknowledge,
  connect,
  hangUp,
  turn,
  VoiceFailure,
  type Connection,
} from "./voiceTransport";
import type { VoiceScope } from "./voiceTransport";
import type { CanvasCommand, VoiceEvent } from "./voiceTypes";

export type VoiceRequest = VoiceScope & { history_id?: string; assisted?: boolean };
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
  const handlers = useRef({ onCommand, onConnected });
  useLayoutEffect(() => {
    phase.current = state.phase;
    handlers.current = { onCommand, onConnected };
  });

  const teardown = useCallback(() => {
    abort.current?.abort();
    abort.current = null;
    connection.current?.close();
    connection.current = null;
  }, []);

  const end = useCallback(
    (reason: Problem = "hangup") => {
      const open = connection.current;
      teardown();
      dispatch({ type: "end", reason });
      if (open)
        void hangUp(course.current, open.voiceId).catch(() =>
          dispatch({ type: "fail", problem: "hangup_unconfirmed" }),
        );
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
      if (event.type === "ended") teardown();
    },
    [teardown],
  );

  const start = useCallback(
    (cid: string, request: VoiceRequest) => {
      teardown();
      course.current = cid;
      const controller = new AbortController();
      abort.current = controller;
      dispatch({ type: "connecting" });
      const lost = () => {
        if (connection.current && isLive(phase.current)) {
          teardown();
          dispatch({ type: "fail", problem: "lost" });
        }
      };
      connect(cid, request, controller.signal, onEvent, lost).then(
        (open) => {
          if (controller.signal.aborted) return open.close();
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
          const problem = error instanceof VoiceFailure ? error.problem : "failed";
          dispatch({ type: "fail", problem, detail: error?.message });
        },
      );
    },
    [onEvent, teardown],
  );

  const control = useCallback(
    (action: "down" | "up" | "cancel" | "stop") => {
      const open = connection.current;
      if (!open) return;
      turn(course.current, open.voiceId, action).catch((error) => {
        teardown();
        const problem = error instanceof VoiceFailure ? error.problem : "lost";
        if (problem === "lost") dispatch({ type: "fail", problem });
        else dispatch({ type: "end", reason: problem });
      });
    },
    [teardown],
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

  return {
    state,
    now,
    open: () => dispatch({ type: "open" }),
    cancel: () => {
      teardown();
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
