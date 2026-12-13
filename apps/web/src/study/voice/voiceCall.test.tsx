import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { renderWithI18n } from "../../test/renderWithI18n";
import { useVoiceCall } from "./useVoiceCall";
import { VoiceControls } from "./VoiceControls";
import type { CanvasCommand } from "./voiceTypes";

const track = { enabled: true, stop: vi.fn() };
class FakeSource {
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
  createOffer = async () => ({ type: "offer", sdp: "v=0 offer" });
  setLocalDescription = async () => undefined;
  setRemoteDescription = vi.fn(async () => undefined);
  close = vi.fn();
}
type Call = { url: string; method: string; body: unknown };
let calls: Call[];
let status = 201;
const posted = (suffix: string) =>
  calls.filter((c) => c.url.endsWith(suffix)).map((c) => c.body as Record<string, unknown>);

beforeEach(() => {
  calls = [];
  status = 201;
  track.enabled = true;
  vi.stubGlobal("navigator", {
    ...navigator,
    mediaDevices: {
      getUserMedia: async () => ({ getTracks: () => [track], getAudioTracks: () => [track] }),
    },
  });
  vi.stubGlobal("RTCPeerConnection", FakePeer);
  vi.stubGlobal("EventSource", FakeSource);
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(() => undefined);
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
      calls.push({ url: String(url), method: init?.method ?? "GET", body });
      if (String(url).endsWith("/voice/calls")) {
        if (status === 503) return Response.json({ detail: "no key" }, { status: 503 });
        if (status === 409)
          return Response.json(
            { detail: "Asking now counts as help.", attempt_id: "a1" },
            { status: 409 },
          );
        return Response.json(
          { sdp: "v=0 answer", voice_id: "v1", history_id: "h1", mode: "tutor" },
          { status: 201 },
        );
      }
      return Response.json({ ok: true });
    }),
  );
});

const received: CanvasCommand[] = [];
function Harness() {
  const voice = useVoiceCall({
    onCommand: (command, ack) => {
      received.push(command);
      void ack("shown");
    },
  });
  return (
    <>
      <button onClick={() => voice.start("course", { concept_id: "c1" })}>Go</button>
      <VoiceControls voice={voice} onRetry={() => undefined} onUseText={() => undefined} />
    </>
  );
}
const emit = (event: Record<string, unknown>) =>
  act(() => FakeSource.last.onmessage?.({ data: JSON.stringify({ n: 1, ...event }) }));
const clock = { elapsed_seconds: 0, silent_seconds: 0, max_seconds: 1800, silence_seconds: 180 };

it("connects through the server, talks with push-to-talk and barges in", async () => {
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  expect(await screen.findByText("Ready · Mic off")).toBeVisible();
  expect(posted("/voice/calls")[0]).toEqual({ sdp: "v=0 offer", concept_id: "c1" });
  expect(track.enabled).toBe(false); // the mic stays closed until a press
  expect(FakeSource.last.url).toContain("/voice/v1/events");
  emit({ type: "ready", voice_id: "v1", history_id: "h1", mode: "tutor", ...clock } as never);

  fireEvent.keyDown(document.body, { key: " " });
  expect(screen.getByRole("status")).toHaveTextContent("Mic on");
  expect(track.enabled).toBe(true);
  fireEvent.keyUp(document.body, { key: " " });
  expect(screen.getByRole("status")).toHaveTextContent("Thinking…");
  expect(track.enabled).toBe(false);
  await waitFor(() => expect(posted("/ptt").map((b) => b.action)).toEqual(["down", "up"]));

  emit({ type: "state", state: "speaking" });
  emit({
    type: "caption",
    item_id: "x",
    role: "assistant",
    order: 1,
    text: "Look here",
    final: false,
  });
  expect(screen.getByRole("status")).toHaveTextContent("Tutor speaking");
  const talk = screen.getByRole("button", { name: "Hold to interrupt" });
  fireEvent.pointerDown(talk, { button: 0, isPrimary: true, pointerId: 1 });
  expect(screen.getByRole("status")).toHaveTextContent("Mic on");
  fireEvent.pointerUp(talk, { pointerId: 1 });
  await waitFor(() =>
    expect(posted("/ptt").map((b) => b.action)).toEqual(["down", "up", "down", "up"]),
  );

  const command = {
    id: "k1",
    seq: 1,
    type: "open_lesson",
    payload: { concept_id: "c1", revision: "r", title: "T" },
  };
  emit({ type: "canvas", command } as never);
  await waitFor(() => expect(posted("/ack")).toEqual([{ command_id: "k1", status: "shown" }]));
  expect(received.map((c) => c.id)).toEqual(["k1"]);

  fireEvent.click(screen.getByRole("button", { name: "End" }));
  expect(screen.getByRole("status")).toHaveTextContent("Call ended");
  await waitFor(() =>
    expect(calls.some((c) => c.method === "DELETE" && c.url.endsWith("/voice/v1"))).toBe(true),
  );
  expect(FakeSource.last.close).toHaveBeenCalled();
});

it("says when the server has no provider key", async () => {
  status = 503;
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  expect(await screen.findByText("OpenAI key missing. Add it on the server.")).toBeVisible();
  expect(track.stop).toHaveBeenCalled();
});

it("ends with a clear reason when the server closes the call", async () => {
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  await screen.findByText("Ready · Mic off");
  emit({ type: "ended", reason: "silence", ...clock } as never);
  expect(screen.getByRole("status")).toHaveTextContent("Call ended after 3 minutes of silence.");
  expect(screen.getByRole("button", { name: "Start again" })).toBeVisible();
});

it("asks for assisted consent when the topic has an unanswered problem", async () => {
  status = 409;
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  expect(await screen.findByText("Asking now counts as help.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull(); // retrying would fail again
});
