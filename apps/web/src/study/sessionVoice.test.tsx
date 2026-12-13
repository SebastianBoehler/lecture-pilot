import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it } from "vitest";
import { renderWithI18n } from "../test/renderWithI18n";
import { Conversation, SessionProvider } from "./Session";
import { DISCLOSURE_VERSION } from "./voice/VoiceControls";
import { api, clock, emit, installVoiceFakes, posted, track } from "./voice/fakeVoice";

beforeEach(() => {
  installVoiceFakes();
  localStorage.setItem("lecturepilot.voiceDisclosure", DISCLOSURE_VERSION);
});

function open() {
  renderWithI18n(
    <SessionProvider>
      <main className="course-screen">
        <div data-reading="">
          <p>Lesson text</p>
        </div>
      </main>
      <Conversation cid="course" scope={{ concept_id: "c1" }} title="Fourier" />
    </SessionProvider>,
  );
  return userEvent.setup();
}

it("keeps the draft and the call's captions when switching back to text", async () => {
  const user = open();
  await user.click(screen.getByRole("button", { name: "Expand tutor" }));
  await user.type(screen.getByLabelText("Tutor message"), "half a thought");
  await user.click(screen.getByRole("button", { name: "Voice" }));
  expect(await screen.findByText("Ready · Mic off")).toBeVisible();
  expect(screen.queryByLabelText("Tutor message")).toBeNull(); // the call replaces the composer
  emit({ type: "ready", voice_id: "v1", history_id: "h1", ...clock });
  emit({ type: "caption", item_id: "a1", role: "assistant", order: 0, text: "What is a period?",
         final: true, played: true }); // prettier-ignore
  await user.click(screen.getByRole("button", { name: "Use text" }));
  expect(screen.getByLabelText("Tutor message")).toHaveValue("half a thought");
  expect(screen.getByText("What is a period?")).toBeVisible(); // saved into the thread
  await waitFor(() =>
    expect(api.calls.some((c) => c.method === "DELETE" && c.url.endsWith("/voice/v1"))).toBe(true),
  );
});

it("keeps status, talk and End visible while the dock is collapsed during a call", async () => {
  const user = open();
  await user.click(screen.getByRole("button", { name: "Voice" }));
  await screen.findByText("Ready · Mic off");
  emit({ type: "caption", item_id: "u1", role: "user", order: 0, text: "Explain aliasing",
         final: true }); // prettier-ignore
  await user.click(screen.getByRole("button", { name: "Collapse tutor" }));
  const dock = screen.getByRole("complementary");
  expect(within(dock).getByRole("status")).toHaveTextContent("Ready · Mic off");
  expect(within(dock).getByRole("button", { name: "Hold to talk" })).toBeVisible();
  expect(within(dock).getByRole("button", { name: "End" })).toBeVisible();
  const compact = dock.querySelector<HTMLElement>(".voice-controls.compact")!;
  expect(within(compact).getByText("Explain aliasing")).toBeVisible(); // last captions
  expect(within(dock).queryByRole("button", { name: "Use text" })).toBeNull();
  fireEvent.click(within(dock).getByRole("button", { name: "End" }));
  expect(within(dock).queryByRole("button", { name: "Hold to talk" })).toBeNull();
});

it("keeps a Space hold when the dock collapses mid-press", async () => {
  const user = open();
  await user.click(screen.getByRole("button", { name: "Voice" }));
  await screen.findByText("Ready · Mic off");
  fireEvent.pointerDown(screen.getByText("Lesson text"));
  fireEvent.keyDown(document.body, { key: " " });
  expect(track.enabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Collapse tutor" })); // controls remount
  fireEvent.keyUp(document.body, { key: " " });
  expect(track.enabled).toBe(false);
  await waitFor(() => expect(posted("/ptt").map((b) => b.action)).toEqual(["down", "up"]));
});

it("cancels and mutes a pointer hold whose button goes away", async () => {
  const user = open();
  await user.click(screen.getByRole("button", { name: "Voice" }));
  await screen.findByText("Ready · Mic off");
  const talk = screen.getByRole("button", { name: "Hold to talk" });
  fireEvent.pointerDown(talk, { button: 0, isPrimary: true, pointerId: 1 });
  expect(track.enabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Collapse tutor" }));
  expect(track.enabled).toBe(false);
  await waitFor(() => expect(posted("/ptt").map((b) => b.action)).toEqual(["down", "cancel"]));
});

it("asks once for assisted help on every open problem in the course", async () => {
  let refused = false;
  installVoiceFakes((url) => {
    if (!url.endsWith("/voice/calls") || refused) return undefined;
    refused = true;
    return Response.json({ detail: "Counts as help.", attempt_id: "a1", attempt_ids: ["a1", "a2"] },
                         { status: 409 }); // prettier-ignore
  });
  const user = open();
  await user.click(screen.getByRole("button", { name: "Voice" }));
  expect(await screen.findByText(/2 unanswered problems/)).toBeVisible();
  await user.click(screen.getByRole("button", { name: "Open assisted tutor" }));
  await screen.findByText("Ready · Mic off");
  expect(posted("/voice/calls")[1]).toMatchObject({
    assisted: true,
    assisted_attempts: ["a1", "a2"],
  });
});

it("keeps unconfirmed tutor speech out of the thread", async () => {
  const user = open();
  await user.click(screen.getByRole("button", { name: "Voice" }));
  await screen.findByText("Ready · Mic off");
  emit({ type: "caption", item_id: "a1", role: "assistant", order: 0, text: "Cut off reply",
         final: true }); // prettier-ignore
  await user.click(screen.getByRole("button", { name: "End" }));
  expect(screen.queryByText("Cut off reply")).toBeNull();
  expect(screen.getByText("Interrupted")).toBeVisible();
});
