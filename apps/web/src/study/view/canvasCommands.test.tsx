import { act, screen, waitFor } from "@testing-library/react";
import { useLayoutEffect } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { renderWithI18n } from "../../test/renderWithI18n";
import { registerTarget } from "../canvasTargets";
import type { CanvasCommand } from "../voice/voiceTypes";
import { CanvasViewer } from "./CanvasViewer";
import { useCanvasCommands, type CanvasControl } from "./useCanvasCommands";

const REVISION = "2026-12-01T10:00:00+00:00";
const lesson = { concept_id: "c1", revision: "2026-12-01T10:00:00Z", title: "Chain rule" };
let canvas: CanvasControl;
const expose = (value: CanvasControl) => {
  canvas = value;
};
function Harness() {
  const control = useCanvasCommands("course", undefined);
  useLayoutEffect(() => expose(control));
  return (
    <>
      <article ref={registerTarget("lesson", "c1")} data-revision={REVISION}>
        <div className="reading">
          <h2>Idea</h2>
          <p>
            Alpha <strong>beta</strong> gamma.
          </p>
          <h2>Rule</h2>
          <p>The “chain rule” multiplies the derivatives. The chain rule again.</p>
        </div>
      </article>
      <article ref={registerTarget("lesson", "c3")} data-revision={REVISION}>
        <p>A lesson body without any heading.</p>
      </article>
      <CanvasViewer cid="course" canvas={control} />
    </>
  );
}
const visible = { top: 100, bottom: 140, height: 40, left: 0, right: 100, width: 100 } as DOMRect;
beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue(visible);
  vi.stubGlobal("scrollBy", vi.fn());
  vi.stubGlobal("scrollTo", vi.fn());
});
let seq = 0;
function command<T extends CanvasCommand["type"]>(
  type: T,
  payload: Extract<CanvasCommand, { type: T }>["payload"],
  id = "cmd-" + ++seq,
) {
  return { id, seq, type, payload } as CanvasCommand;
}
function send(c: CanvasCommand) {
  const ack = vi.fn(() => Promise.resolve());
  act(() => canvas.receive(c, ack));
  return ack;
}

it("rings a section and acknowledges only once it is painted and visible", async () => {
  renderWithI18n(<Harness />);
  const ack = send(command("focus", { ...lesson, target: "section-2" }));
  await waitFor(() => expect(ack).toHaveBeenCalledWith("shown"));
  expect(screen.getByRole("heading", { name: "Rule" })).toHaveClass("canvas-ring");
  expect(document.activeElement).toBe(document.body); // a canvas command never takes focus
});

it("highlights the exact occurrence, keeps one annotation and ignores duplicates", async () => {
  renderWithI18n(<Harness />);
  const first = command("highlight", {
    ...lesson, block_id: "section-2", quote: "Chain RULE", occurrence: 2,
  }); // prettier-ignore
  const ack = send(first);
  await waitFor(() => expect(ack).toHaveBeenCalledWith("shown"));
  const marks = () => [...document.querySelectorAll("mark.canvas-mark")];
  expect(marks().map((m) => m.textContent)).toEqual(["chain rule"]);
  expect(marks()[0].previousSibling?.textContent).toMatch(/derivatives\. The $/);
  const again = send(first);
  const next = send(
    command("highlight", { ...lesson, block_id: "section-1", quote: "beta", occurrence: 1 }),
  );
  await waitFor(() => expect(next).toHaveBeenCalledWith("shown"));
  expect(again).not.toHaveBeenCalled();
  expect(marks().map((m) => m.textContent)).toEqual(["beta"]);
});

it("reports a missing quote or a stale lesson as not shown", async () => {
  renderWithI18n(<Harness />);
  const missing = send(
    command("highlight", { ...lesson, block_id: "section-1", quote: "delta", occurrence: 1 }),
  );
  await waitFor(() => expect(missing).toHaveBeenCalledWith("failed"));
  const stale = send(
    command("focus", { ...lesson, revision: "2025-01-01T00:00:00Z", target: "section-1" }),
  );
  await waitFor(() => expect(stale).toHaveBeenCalledWith("failed"), { timeout: 4_000 });
  // Straight quotes in the payload match the lesson's typographic quotes.
  const quoted = send(
    command("highlight", {
      ...lesson,
      block_id: "section-2",
      quote: '"chain rule"',
      occurrence: 1,
    }),
  );
  await waitFor(() => expect(quoted).toHaveBeenCalledWith("shown"));
  expect(document.querySelector("mark.canvas-mark")?.textContent).toBe("“chain rule”");
});

it("defers commands while the learner scrolls and runs the latest on resume", async () => {
  renderWithI18n(<Harness />);
  act(() => void window.dispatchEvent(new WheelEvent("wheel")));
  expect(canvas.following).toBe(false);
  const ack = send(command("focus", { ...lesson, target: "section-1" }));
  await waitFor(() => expect(ack).toHaveBeenCalledWith("deferred"));
  expect(document.querySelector(".canvas-ring")).toBeNull();
  act(() => canvas.resume());
  await waitFor(() => expect(document.querySelector(".canvas-ring")).not.toBeNull());
  expect(ack).toHaveBeenCalledTimes(1); // one ack per command: the deferral was final
});

it("shows a revisited view at once, even while following is paused", async () => {
  renderWithI18n(<Harness />);
  act(() => void window.dispatchEvent(new WheelEvent("wheel")));
  const focus = command("focus", { ...lesson, target: "section-2" });
  const ack = send(focus);
  await waitFor(() => expect(ack).toHaveBeenCalledWith("deferred"));
  expect(canvas.views[0].status).toBe("paused");
  act(() => canvas.revisit(focus)); // the learner clicked its chip
  await waitFor(() =>
    expect(screen.getByRole("heading", { name: "Rule" })).toHaveClass("canvas-ring"),
  );
  await waitFor(() => expect(canvas.views[0].status).toBe("shown"));
  expect(canvas.following).toBe(false); // one view on request; the tutor still does not steer
});

it("follows again once the learner has stopped scrolling; the panel never pauses it", async () => {
  renderWithI18n(<Harness />);
  const panel = document.createElement("div");
  panel.className = "conversation";
  document.body.append(panel);
  act(() => void panel.dispatchEvent(new WheelEvent("wheel", { bubbles: true })));
  expect(canvas.following).toBe(true); // scrolling the transcript is not reading elsewhere
  const real = performance.now.bind(performance);
  let shift = 0;
  const clock = vi.spyOn(performance, "now").mockImplementation(() => real() + shift);
  act(() => void window.dispatchEvent(new WheelEvent("wheel")));
  expect(canvas.following).toBe(false);
  shift = 16_000; // the learner has been still for longer than a scroll pause lasts
  const ack = send(command("focus", { ...lesson, target: "section-1" }));
  await waitFor(() => expect(ack).toHaveBeenCalledWith("shown"));
  expect(canvas.following).toBe(true);
  clock.mockRestore();
  act(() => canvas.pause()); // the button: stays paused however long it is still
  const held = send(command("focus", { ...lesson, target: "section-2" }));
  await waitFor(() => expect(held).toHaveBeenCalledWith("deferred"));
  panel.remove();
});

it("never rings the block in place of a quote it cannot mark", async () => {
  renderWithI18n(<Harness />);
  const across = { ...lesson, block_id: "section-1", quote: "Alpha beta", occurrence: 1 };
  const ack = send(command("highlight", across)); // spans <strong>: no exact mark possible
  await waitFor(() => expect(ack).toHaveBeenCalledWith("failed"));
  expect(ack).toHaveBeenCalledTimes(1);
  expect(document.querySelector(".canvas-ring, mark")).toBeNull();
});

const settle = () => act(() => new Promise((done) => setTimeout(done, 300)));

it("drops queued commands on reset without acknowledging them", async () => {
  renderWithI18n(<Harness />);
  const ack = vi.fn(() => Promise.resolve());
  act(() => {
    canvas.receive(command("focus", { ...lesson, target: "section-1" }), ack);
    canvas.reset();
  });
  await settle();
  expect(ack).not.toHaveBeenCalled();
  expect(document.querySelector(".canvas-ring")).toBeNull();
});

it("drops a command whose lesson was still loading when the canvas reset", async () => {
  renderWithI18n(<Harness />);
  const later = "2026-12-02T10:00:00Z";
  const ack = send(command("focus", { ...lesson, revision: later, target: "section-1" }));
  act(() => canvas.reset()); // e.g. the call ended while the lesson loaded
  document.querySelector("article")!.setAttribute("data-revision", later);
  await settle();
  expect(ack).not.toHaveBeenCalled();
  expect(document.querySelector(".canvas-ring")).toBeNull();
});

it("reports a lesson without a heading as unavailable, never its whole body", async () => {
  renderWithI18n(<Harness />);
  const opened = command("open_lesson", { ...lesson, concept_id: "c3" });
  const ack = send(opened);
  await waitFor(() => expect(ack).toHaveBeenCalledWith("failed"));
  expect(canvas.views.find((v) => v.command.id === opened.id)?.status).toBe("unavailable");
});

it("acknowledges a lesson only when its heading is visible", async () => {
  renderWithI18n(<Harness />);
  const shown = send(command("open_lesson", lesson));
  await waitFor(() => expect(shown).toHaveBeenCalledWith("shown"));
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (
    this: HTMLElement,
  ) {
    return this.tagName === "H2" ? ({ ...visible, top: 2000, bottom: 2040 } as DOMRect) : visible;
  });
  const below = send(command("open_lesson", lesson)); // the article shows, its heading does not
  await waitFor(() => expect(below).toHaveBeenCalledWith("failed"));
});

it("opens a course page in the viewer and acknowledges after its text renders", async () => {
  const fetch = vi.fn(async () => Response.json({ text: "Page three text" }));
  vi.stubGlobal("fetch", fetch);
  renderWithI18n(<Harness />);
  const page = {
    material_digest: "abc",
    page: 3,
    path: "slides/week1.pdf",
    page_count: 9,
    has_image: false,
  };
  const ack = send(command("open_page", page));
  await waitFor(() => expect(ack).toHaveBeenCalledWith("shown"));
  expect(screen.getByText("Page three text")).toBeVisible();
  expect(String(fetch.mock.calls[0])).toContain("/pages/abc/3");
  await act(async () => screen.getByRole("button", { name: "Close view" }).click());
  expect(screen.queryByText("Page three text")).toBeNull();
});

it("fails the acknowledgement when the page cannot load", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => new Response(null, { status: 404 })),
  );
  renderWithI18n(<Harness />);
  const page = { material_digest: "abc", page: 4, path: "a.pdf", page_count: 9, has_image: false };
  const ack = send(command("open_page", page));
  await waitFor(() => expect(ack).toHaveBeenCalledWith("failed"));
});

it("moves and restores the reading pane above the mobile tutor", async () => {
  renderWithI18n(
    <div className="session-layout">
      <main style={{ overflowY: "auto" }}>
        <Harness />
      </main>
      <aside className="conversation" />
    </div>,
  );
  const pane = screen.getByRole("main");
  pane.scrollTop = 320;
  pane.scrollBy = vi.fn();
  pane.scrollTo = vi.fn();
  screen.getByRole("complementary").getBoundingClientRect = () => ({
    ...visible,
    top: 460,
  });
  const heading = screen.getByRole("heading", { name: "Rule" });
  heading.getBoundingClientRect = vi
    .fn()
    .mockReturnValueOnce({ ...visible, top: 490, bottom: 530 })
    .mockReturnValue(visible);
  const ack = send(command("focus", { ...lesson, target: "section-2" }));
  await waitFor(() => expect(ack).toHaveBeenCalledWith("shown"));
  expect(pane.scrollBy).toHaveBeenCalledWith({ top: 86, behavior: "instant" });
  act(() => canvas.returnToWork());
  expect(pane.scrollTo).toHaveBeenCalledWith({ top: 320, behavior: "instant" });
});
