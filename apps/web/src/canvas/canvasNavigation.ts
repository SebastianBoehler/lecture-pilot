export function scrollToCanvasAnchor(id: string) {
  const anchor = document.getElementById(id);
  if (typeof anchor?.scrollIntoView !== "function") return false;
  const isSection = anchor.classList.contains("canvas-section");
  const reducedMotion = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  anchor.scrollIntoView({
    behavior: reducedMotion ? "instant" : "smooth",
    block: isSection ? "start" : "center",
  });
  return true;
}
