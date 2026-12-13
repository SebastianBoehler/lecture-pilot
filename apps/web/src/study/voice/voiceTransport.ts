// Browser side of a voice call: microphone, WebRTC peer, the SSE event stream and the
// turn-control POSTs. The server holds the key, configures the session and runs every tool;
// this file only moves audio and relays events (docs/voice.md).
import { apiUrl, jsonPost } from "../../shared/api";
import { readApiError } from "../../shared/apiError";
import { id, study } from "../api";
import type { Problem } from "./voiceReducer";
import type { VoiceEvent } from "./voiceTypes";

export type VoiceScope = { attempt_id: string } | { concept_id: string };
export type CallRequest = VoiceScope & {
  history_id?: string;
  assisted?: boolean;
  assisted_attempts?: string[]; // unanswered attempts outside the scope, opted into as help
};
export class VoiceFailure extends Error {
  constructor(
    readonly problem: Problem,
    message: string = problem,
    readonly attempts?: string[],
  ) {
    super(message);
  }
}
export type Connection = {
  voiceId: string;
  historyId: string;
  setMic: (on: boolean) => void;
  setPlayback: (on: boolean) => void;
  close: () => void;
};

const base = (cid: string, voiceId: string) => study(cid) + "/voice/" + id(voiceId);

async function microphone(): Promise<MediaStream> {
  if (!navigator.mediaDevices?.getUserMedia) throw new VoiceFailure("no_mic");
  try {
    return await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (error) {
    const name = (error as { name?: string })?.name;
    if (name === "NotFoundError" || name === "OverconstrainedError")
      throw new VoiceFailure("no_mic");
    throw new VoiceFailure("mic_denied");
  }
}

async function exchange(cid: string, body: CallRequest & { sdp: string }) {
  const response = await fetch(apiUrl(study(cid) + "/voice/calls"), jsonPost(body));
  const payload = await response.json().catch(() => null);
  if (response.status === 503) throw new VoiceFailure("key", readApiError(payload, "503"));
  if (response.status === 409) {
    const p = (payload && typeof payload === "object" ? payload : {}) as Record<string, unknown>;
    // Unanswered attempts in the course: voice is possible only as assisted practice on
    // every one of them (the server lists them all).
    const ids = Array.isArray(p.attempt_ids) ? p.attempt_ids.map(String) : null;
    const consent = ids?.length && !p.code && !p.worksheet_id;
    const problem = "mock_id" in p ? "exam" : consent ? "consent" : "activity";
    throw new VoiceFailure(problem, readApiError(payload, "409"), consent ? ids! : undefined);
  }
  if (!response.ok) throw new VoiceFailure("failed", readApiError(payload, "HTTP"));
  return payload as { sdp: string; voice_id: string; history_id: string };
}

/** Opens a call. Every await checks `signal`; a late result is torn down, never used. */
export async function connect(
  cid: string,
  request: CallRequest,
  signal: AbortSignal,
  onEvent: (event: VoiceEvent) => void,
  onLost: () => void,
): Promise<Connection> {
  const cleanup: (() => void)[] = [];
  const close = () => cleanup.splice(0).forEach((step) => step());
  const check = () => {
    if (signal.aborted) {
      close();
      throw new DOMException("Cancelled", "AbortError");
    }
  };
  try {
    const media = await microphone();
    cleanup.push(() => media.getTracks().forEach((t) => t.stop()));
    check();
    const [track] = media.getAudioTracks();
    track.enabled = false; // push-to-talk: no audio until a press
    const peer = new RTCPeerConnection();
    cleanup.push(() => peer.close());
    const audio = new Audio();
    audio.autoplay = true;
    cleanup.push(() => {
      audio.pause();
      audio.srcObject = null;
    });
    peer.ontrack = (event) => {
      audio.srcObject = event.streams[0] ?? new MediaStream([event.track]);
    };
    peer.addTrack(track, media);
    const offer = await peer.createOffer();
    await peer.setLocalDescription(offer);
    check();
    const call = await exchange(cid, {
      sdp: peer.localDescription?.sdp ?? offer.sdp ?? "",
      ...request,
    });
    let open = false; // until returned, an abandoned call is hung up here
    cleanup.push(() => {
      if (!open) void hangUp(cid, call.voice_id).catch(() => undefined);
    });
    check();
    await peer.setRemoteDescription({ type: "answer", sdp: call.sdp });
    check();
    const events = new EventSource(apiUrl(base(cid, call.voice_id) + "/events"));
    cleanup.unshift(() => events.close());
    events.onmessage = (message) => {
      try {
        onEvent(JSON.parse(message.data) as VoiceEvent);
      } catch {
        /* a malformed event is ignored */
      }
    };
    events.onerror = () => {
      if (events.readyState === EventSource.CLOSED) onLost();
    };
    peer.onconnectionstatechange = () => {
      if (peer.connectionState === "failed") onLost();
    };
    open = true;
    return {
      voiceId: call.voice_id,
      historyId: call.history_id,
      setMic: (on) => {
        track.enabled = on;
      },
      setPlayback: (on) => {
        audio.muted = !on;
      },
      close,
    };
  } catch (error) {
    close();
    throw error;
  }
}

export async function turn(
  cid: string,
  voiceId: string,
  action: "down" | "up" | "cancel" | "stop",
) {
  const response = await fetch(apiUrl(base(cid, voiceId) + "/ptt"), jsonPost({ action }));
  if (response.ok) return;
  // 409 {reason}: the server ended the call (e.g. a mock opened); say why, not "lost".
  const payload = await response.json().catch(() => null);
  const reason = payload && typeof payload.reason === "string" ? payload.reason : "";
  throw new VoiceFailure(response.status === 409 && reason ? (reason as Problem) : "lost");
}

export async function acknowledge(
  cid: string,
  voiceId: string,
  commandId: string,
  status: "shown" | "deferred" | "failed",
) {
  const response = await fetch(
    apiUrl(base(cid, voiceId) + "/ack"),
    jsonPost({ command_id: commandId, status }),
  );
  if (!response.ok) throw new Error("ack");
}

export async function hangUp(cid: string, voiceId: string) {
  const response = await fetch(apiUrl(base(cid, voiceId)), { method: "DELETE" });
  if (!response.ok && response.status !== 404) throw new VoiceFailure("hangup_unconfirmed");
}
