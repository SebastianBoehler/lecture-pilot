export type CourseTab = "today" | "map" | "lessons" | "exam";

export type AppRoute =
  | { view: "courses" }
  | { view: "course-new" }
  | { view: "course"; courseId: string; tab: CourseTab }
  | { view: "course-settings"; courseId: string }
  | { view: "materials"; courseId: string }
  | { view: "lesson"; courseId: string; lectureId: string }
  | { view: "profile" }
  | { view: "privacy" };

export type View = AppRoute["view"];

const COURSE_TABS: CourseTab[] = ["today", "map", "lessons", "exam"];

export function readAppRoute(location: Pick<Location, "pathname">): AppRoute {
  const segments = location.pathname.split("/").filter(Boolean).map(decodeSegment);
  const [root, courseId, section, lectureId] = segments;
  if (root === "profile" && segments.length === 1) return { view: "profile" };
  if (root === "privacy" && segments.length === 1) return { view: "privacy" };
  if (root !== "courses" || !courseId) return { view: "courses" };
  if (courseId === "new" && segments.length === 2) return { view: "course-new" };
  if (section === "lectures" && lectureId && segments.length === 4) {
    return { view: "lesson", courseId, lectureId };
  }
  if (segments.length === 3 && section === "materials") return { view: "materials", courseId };
  if (segments.length === 3 && section === "settings") return { view: "course-settings", courseId };
  const tab = COURSE_TABS.find((candidate) => candidate === section);
  if (segments.length === 2 || (segments.length === 3 && tab)) {
    return { view: "course", courseId, tab: tab ?? "today" };
  }
  return { view: "courses" };
}

export function routePath(route: AppRoute): string {
  switch (route.view) {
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
    case "materials":
      return `${coursePath(route.courseId)}/materials`;
    case "lesson":
      return `${coursePath(route.courseId)}/lectures/${encodeURIComponent(route.lectureId)}`;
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
