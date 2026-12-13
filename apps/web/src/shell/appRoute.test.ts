import { describe, expect, it } from "vitest";

import { readAppRoute, routePath, type AppRoute } from "./appRoute";

describe("app routes", () => {
  it("distinguishes missing pages from the course list", () => {
    expect(read("/")).toEqual({ view: "courses" });
    expect(read("/professor/courses")).toEqual({ view: "missing" });
    expect(read("/workspaces")).toEqual({ view: "missing" });
  });

  it("round-trips every route through its path", () => {
    const routes: AppRoute[] = [
      { view: "courses" },
      { view: "missing" },
      { view: "course-new" },
      { view: "course", courseId: "machine learning", tab: "today" },
      { view: "course", courseId: "machine learning", tab: "map" },
      { view: "course", courseId: "machine learning", tab: "lessons" },
      { view: "course", courseId: "machine learning", tab: "exam" },
      { view: "course-settings", courseId: "machine learning" },
      { view: "materials", courseId: "machine learning" },
      { view: "lesson", courseId: "machine learning", conceptId: "concept-03" },
      { view: "attempt", courseId: "a", attemptId: "a 1" },
      { view: "mock", courseId: "b", mockId: "m1" },
      {
        view: "lesson",
        courseId: "ml",
        conceptId: "c",
        activity: { blockId: "q", attemptId: "a" },
      },
      { view: "lesson", courseId: "ml", conceptId: "c", practice: { entryId: "e", itemId: "i" } },
      { view: "profile" },
      { view: "privacy" },
    ];
    for (const route of routes) expect(read(routePath(route))).toEqual(route);
  });

  it("opens a course on its Today tab", () => {
    expect(routePath({ view: "course", courseId: "ml", tab: "today" })).toBe("/courses/ml");
    expect(read("/courses/ml/unknown")).toEqual({ view: "missing" });
  });
});

function read(path: string) {
  const url = new URL(path, "http://127.0.0.1:5173");
  return readAppRoute({ pathname: url.pathname });
}
