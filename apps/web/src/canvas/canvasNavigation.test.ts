import { afterEach, expect, it, vi } from "vitest";

import { scrollToCanvasAnchor } from "./canvasNavigation";

afterEach(() => {
  document.body.replaceChildren();
  vi.restoreAllMocks();
});

it("scrolls sections to their start and blocks to the center", () => {
  const section = document.createElement("section");
  section.id = "topic";
  section.className = "canvas-section";
  section.scrollIntoView = vi.fn();
  const block = document.createElement("div");
  block.id = "topic-check";
  block.scrollIntoView = vi.fn();
  section.append(block);
  document.body.append(section);

  expect(scrollToCanvasAnchor("topic")).toBe(true);
  expect(section.scrollIntoView).toHaveBeenCalledWith({ behavior: "smooth", block: "start" });
  expect(scrollToCanvasAnchor("topic-check")).toBe(true);
  expect(block.scrollIntoView).toHaveBeenCalledWith({ behavior: "smooth", block: "center" });
  expect(scrollToCanvasAnchor("missing")).toBe(false);
});
