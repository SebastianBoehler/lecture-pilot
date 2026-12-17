import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { renderWithI18n } from "../../test/renderWithI18n";
import { useVoiceCall } from "./useVoiceCall";
import { VoiceControls } from "./VoiceControls";
import { FakeSource, api, installVoiceFakes, posted, track } from "./fakeVoice";

beforeEach(() => installVoiceFakes());

function Harness() {
  const voice = useVoiceCall({ onCommand: () => undefined });
  return (
    <>
      <main className="course-screen">
        <div data-reading="">
          <p>Lesson text</p>
        </div>
        <p>Problem statement</p>
      </main>
      <button onClick={() => voice.start("course", { concept_id: "c1" })}>Go</button>
      <VoiceControls voice={voice} onRetry={() => undefined} onUseText={() => undefined} />
    </>
  );
}
const deleted = () => api.calls.filter((c) => c.method === "DELETE").map((c) => c.url);

it("hangs up on the server when the transport is lost", async () => {
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  await screen.findByText("Ready · Mic off");
  const source = FakeSource.last;
  source.readyState = FakeSource.CLOSED;
  act(() => source.onerror?.());
  expect(screen.getByRole("status")).toHaveTextContent("Connection lost");
  await waitFor(() => expect(deleted()).toEqual([expect.stringMatching(/\/voice\/v1$/)]));
});

it("ignores a push-to-talk failure that arrives after a new call started", async () => {
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  await screen.findByText("Ready · Mic off");
  let fail: (response: Response) => void = () => undefined;
  api.reply = (url) =>
    url.endsWith("/ptt") ? new Promise<Response>((done) => (fail = done)) : undefined;
  const talk = screen.getByRole("button", { name: "Hold to talk" });
  fireEvent.pointerDown(talk, { button: 0, isPrimary: true, pointerId: 1 });
  fireEvent.click(screen.getByRole("button", { name: "End" }));
  api.reply = () => undefined;
  fireEvent.click(screen.getByText("Go"));
  await screen.findByText("Ready · Mic off");
  await act(async () => fail(Response.json({ reason: "exam_conditions" }, { status: 409 })));
  expect(screen.getByRole("status")).toHaveTextContent("Ready · Mic off");
});

it("takes Space only on the lesson reading surface, not other page text", async () => {
  renderWithI18n(<Harness />);
  fireEvent.click(screen.getByText("Go"));
  await screen.findByText("Ready · Mic off");
  fireEvent.pointerDown(screen.getByText("Problem statement"));
  fireEvent.keyDown(document.body, { key: " " });
  expect(screen.getByRole("status")).toHaveTextContent("Ready · Mic off");
  fireEvent.pointerDown(screen.getByText("Lesson text"));
  fireEvent.keyDown(document.body, { key: " " });
  expect(screen.getByRole("status")).toHaveTextContent("Mic on");
  expect(track.enabled).toBe(true);
  fireEvent.keyUp(document.body, { key: " " });
  await waitFor(() => expect(posted("/ptt").map((b) => b.action)).toEqual(["down", "up"]));
});

it("hangs up a late connection after the dock unmounts", async () => {
  const { unmount } = renderWithI18n(<Harness />);
  vi.stubGlobal(
    "EventSource",
    class extends FakeSource {
      constructor(url: string) {
        super(url);
        queueMicrotask(unmount);
      }
    },
  );
  await act(async () => fireEvent.click(screen.getByText("Go")));
  expect(FakeSource.last.close).toHaveBeenCalledTimes(1);
  expect(deleted()).toEqual([expect.stringMatching(/\/course\/study\/voice\/v1$/)]);
});
