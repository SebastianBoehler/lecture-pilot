// Test doubles for a voice call: microphone, peer connection, event stream and the voice API.
import { act } from "@testing-library/react";
import { vi } from "vitest";

export const track = { enabled: true, stop: vi.fn() };
export class FakeSource {
  static last: FakeSource;
  static CLOSED = 2;
  readyState = 1;
  onmessage: ((m: { data: string }) => void) | null = null;
  onerror: (() => void) | null = null;
  constructor(readonly url: string) {
    FakeSource.last = this;
  }
  close = vi.fn();
}
class FakePeer {
  localDescription = { sdp: "v=0 offer" };
  connectionState = "new";
  ontrack = null;
  onconnectionstatechange = null;
  addTrack = vi.fn();
  createDataChannel = vi.fn();
  createOffer = async () => ({ type: "offer", sdp: "v=0 offer" });
  setLocalDescription = async () => undefined;
  setRemoteDescription = vi.fn(async () => undefined);
  close = vi.fn();
}
export const peers: FakePeer[] = [];
type Call = { url: string; method: string; body: unknown };
type Reply = (url: string, init?: RequestInit) => Response | Promise<Response> | undefined;
export const api = { calls: [] as Call[], reply: (() => undefined) as Reply };
export const posted = (suffix: string) =>
  api.calls.filter((c) => c.url.endsWith(suffix)).map((c) => c.body as Record<string, unknown>);

export function installVoiceFakes(reply: Reply = () => undefined) {
  api.calls = [];
  api.reply = reply;
  peers.length = 0;
  track.enabled = true;
  track.stop.mockClear();
  vi.stubGlobal("navigator", {
    ...navigator,
    mediaDevices: {
      getUserMedia: async () => ({ getTracks: () => [track], getAudioTracks: () => [track] }),
    },
  });
  vi.stubGlobal(
    "RTCPeerConnection",
    class extends FakePeer {
      constructor() {
        super();
        peers.push(this);
      }
    },
  );
  vi.stubGlobal("EventSource", FakeSource);
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
      api.calls.push({ url: String(url), method: init?.method ?? "GET", body });
      const custom = await api.reply(String(url), init);
      if (custom) return custom;
      if (String(url).endsWith("/voice/calls"))
        return Response.json({ sdp: "v=0 answer", voice_id: "v1", history_id: "h1" }, { status: 201 }); // prettier-ignore
      return Response.json({ ok: true });
    }),
  );
}

export const clock = {
  elapsed_seconds: 0,
  silent_seconds: 0,
  max_seconds: 1800,
  silence_seconds: 180,
};
export const emit = (event: Record<string, unknown>) =>
  act(() => FakeSource.last.onmessage?.({ data: JSON.stringify({ n: 1, ...event }) }));
