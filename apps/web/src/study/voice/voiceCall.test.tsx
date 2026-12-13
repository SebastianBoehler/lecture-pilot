import { fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it } from "vitest";
import { renderWithI18n } from "../../test/renderWithI18n";
import { useVoiceCall } from "./useVoiceCall";
import { VoiceControls } from "./VoiceControls";
import type { CanvasCommand } from "./voiceTypes";
import { FakeSource, clock, emit, installVoiceFakes, peers, posted, api, track } from "./fakeVoice";

let status = 201;
beforeEach(() => {
  status = 201;
  installVoiceFakes((url) => {
    if (!url.endsWith("/voice/calls")) return undefined;
    if (status === 503) return Response.json({ detail: "no key" }, { status: 503 });
    if (status === 409)
      return Response.json({ detail: "Asking now counts as help.", attempt_id: "a1", attempt_ids: ["a1"] }, { status: 409 }); // prettier-ignore
  });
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
      <main className="course-screen">
        <p data-reading="">Reading text</p>
        <input aria-label="Answer" />
      </main>
      <button onClick={() => voice.start("course", { concept_id: "c1" })}>Go</button>
      <VoiceControls voice={voice} onRetry={() => undefined} onUseText={() => undefined} />
    </>
  );
}

it("connects through the server, talks with push-to-talk and barges in", async () => {
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  expect(await screen.findByText("Ready · Mic off")).toBeVisible();
  expect(posted("/voice/calls")[0]).toEqual({ sdp: "v=0 offer", concept_id: "c1" });
  expect(track.enabled).toBe(false); // the mic stays closed until a press
  expect(FakeSource.last.url).toContain("/voice/v1/events");
  expect(peers[0].createDataChannel).not.toHaveBeenCalled(); // session control stays server-side
  emit({ type: "ready", voice_id: "v1", history_id: "h1", ...clock } as never);

  fireEvent.keyDown(document.body, { key: " " }); // no reading surface clicked yet
  fireEvent.keyDown(screen.getByLabelText("Answer"), { key: " " }); // typing keeps its Space
  expect(screen.getByRole("status")).toHaveTextContent("Ready · Mic off");
  fireEvent.pointerDown(screen.getByText("Reading text"));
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
    expect(api.calls.some((c) => c.method === "DELETE" && c.url.endsWith("/voice/v1"))).toBe(true),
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

it("focuses the talk button once ready, so Space talks at once", async () => {
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  (document.activeElement as HTMLElement | null)?.blur();
  await screen.findByText("Ready · Mic off");
  const talk = screen.getByRole("button", { name: "Hold to talk" });
  expect(talk).toHaveFocus();
  expect(talk).toHaveAttribute("aria-keyshortcuts", "Space");
  expect(talk).toHaveTextContent("Space");
});

it("says why the tutor stayed silent, until the next turn", async () => {
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  await screen.findByText("Ready · Mic off");
  emit({ type: "notice", code: "insufficient_quota" });
  expect(screen.getByRole("alert")).toHaveTextContent("OpenAI credits are exhausted.");
  fireEvent.pointerDown(screen.getByRole("button", { name: "Hold to talk" }), { button: 0, isPrimary: true }); // prettier-ignore
  expect(screen.queryByRole("alert")).toBeNull();
});

it("asks for assisted consent when the topic has an unanswered problem", async () => {
  status = 409;
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  expect(await screen.findByText("Asking now counts as help.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull(); // retrying would fail again
});

it("says why when the server ended the call at a push-to-talk press", async () => {
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  await screen.findByText("Ready · Mic off");
  api.reply = (url) =>
    url.endsWith("/ptt")
      ? Response.json({ detail: "ended", reason: "exam_conditions" }, { status: 409 })
      : undefined;
  fireEvent.keyDown(screen.getByRole("button", { name: "Hold to talk" }), { key: " " });
  expect(await screen.findByText("Voice is off during exams and open mocks.")).toBeVisible();
  expect(track.stop).toHaveBeenCalled();
});
