import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it } from "vitest";
import { renderWithI18n } from "../test/renderWithI18n";
import { Conversation, SessionProvider } from "./Session";
import { DISCLOSURE_VERSION } from "./voice/VoiceControls";
import { api, clock, emit, installVoiceFakes } from "./voice/fakeVoice";

beforeEach(() => {
  installVoiceFakes();
  localStorage.setItem("lecturepilot.voiceDisclosure", DISCLOSURE_VERSION);
});

function open() {
  renderWithI18n(
    <SessionProvider>
      <main className="course-screen">
        <p>Lesson text</p>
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
         final: true }); // prettier-ignore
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
