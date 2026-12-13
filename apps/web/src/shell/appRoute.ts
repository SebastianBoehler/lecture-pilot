export type CourseTab = "today" | "map" | "lessons" | "exam" | "progress";

export type AppRoute =
  | { view: "missing" }
  | { view: "courses" }
  | { view: "course-new" }
  | { view: "course"; courseId: string; tab: CourseTab }
  | { view: "course-settings"; courseId: string }
  | { view: "proposal"; courseId: string }
  | { view: "materials"; courseId: string }
  | {
      view: "lesson";
      courseId: string;
      conceptId: string;
      practice?: { entryId: string; itemId: string };
      activity?: { blockId: string; attemptId: string };
    }
  | { view: "attempt"; courseId: string; attemptId: string }
  | { view: "worksheet"; worksheetId: string }
  | { view: "mock"; courseId: string; mockId: string }
  | { view: "profile" }
  | { view: "privacy" };

export type Go = (route: AppRoute, replace?: boolean) => void;
export type View = AppRoute["view"];

const COURSE_TABS: CourseTab[] = ["today", "map", "lessons", "exam", "progress"];

export function readAppRoute(location: Pick<Location, "pathname">): AppRoute {
  const segments = location.pathname.split("/").filter(Boolean).map(decodeSegment);
  const [root, courseId, section, conceptId] = segments;
  if (root === "worksheets" && courseId && segments.length === 2)
    return { view: "worksheet", worksheetId: courseId };
  if (root === "profile" && segments.length === 1) return { view: "profile" };
  if (root === "privacy" && segments.length === 1) return { view: "privacy" };
  if (!root || (root === "courses" && !courseId)) return { view: "courses" };
  if (root !== "courses") return { view: "missing" };
  if (courseId === "new" && segments.length === 2) return { view: "course-new" };
  if (segments.length === 4 && conceptId) {
    if (section === "attempts") return { view: "attempt", courseId, attemptId: conceptId };
    if (section === "mocks") return { view: "mock", courseId, mockId: conceptId };
  }
  if (section === "lessons" && conceptId && segments[4] === "practice" && segments.length === 7)
    return {
      view: "lesson",
      courseId,
      conceptId,
      practice: { entryId: segments[5], itemId: segments[6] },
    };
  if (section === "lessons" && conceptId && segments.length === 6) {
    return {
      view: "lesson",
      courseId,
      conceptId,
      activity: { blockId: segments[4], attemptId: segments[5] },
    };
  }
  if (section === "lessons" && conceptId && segments.length === 4) {
    return { view: "lesson", courseId, conceptId };
  }
  if (segments.length === 3 && section === "proposal") return { view: "proposal", courseId };
  if (segments.length === 3 && section === "materials") return { view: "materials", courseId };
  if (segments.length === 3 && section === "settings") return { view: "course-settings", courseId };
  const tab = COURSE_TABS.find((candidate) => candidate === section);
  if (segments.length === 2 || (segments.length === 3 && tab)) {
    return { view: "course", courseId, tab: tab ?? "today" };
  }
  return { view: "missing" };
}

export function routePath(route: AppRoute): string {
  switch (route.view) {
    case "missing":
      return "/404";
    case "courses":
      return "/";
    case "course-new":
      return "/courses/new";
    case "profile":
      return "/profile";
    case "privacy":
      return "/privacy";
    case "course":
      return route.tab === "today"
        ? coursePath(route.courseId)
        : `${coursePath(route.courseId)}/${route.tab}`;
    case "course-settings":
      return `${coursePath(route.courseId)}/settings`;
    case "proposal":
      return coursePath(route.courseId) + "/proposal";
    case "materials":
      return `${coursePath(route.courseId)}/materials`;
    case "attempt":
      return coursePath(route.courseId) + "/attempts/" + encodeURIComponent(route.attemptId);
    case "worksheet":
      return "/worksheets/" + encodeURIComponent(route.worksheetId);
    case "mock":
      return coursePath(route.courseId) + "/mocks/" + encodeURIComponent(route.mockId);
    case "lesson":
      return (
        `${coursePath(route.courseId)}/lessons/${encodeURIComponent(route.conceptId)}` +
        (route.practice
          ? "/practice/" +
            encodeURIComponent(route.practice.entryId) +
            "/" +
            encodeURIComponent(route.practice.itemId)
          : route.activity
            ? "/" +
              encodeURIComponent(route.activity.blockId) +
              "/" +
              encodeURIComponent(route.activity.attemptId)
            : "")
      );
  }
}

function coursePath(courseId: string) {
  return `/courses/${encodeURIComponent(courseId)}`;
}

function decodeSegment(segment: string) {
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment;
  }
}
