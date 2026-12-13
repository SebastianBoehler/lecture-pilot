import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { LearnerProfileState } from "../profile/useLearnerProfile";
import type { Course } from "../shared/types";
import type { CourseTab } from "../shell/appRoute";
import { renderWithI18n } from "../test/renderWithI18n";
import { CoursePage } from "./CoursePage";

afterEach(() => vi.unstubAllGlobals());

const course: Course = {
  id: "course-1",
  title: "Statistics",
  language: "en",
  exam_date: null,
  daily_minutes: null,
  exam_notes: null,
  material_count: 3,
};

const lectureRows = [
  { lecture: { id: "lecture-01", title: "Foundations", date: "2026-04-01" }, content_ready: true },
  { lecture: { id: "lecture-02", title: "Risk", date: "2026-04-08" }, content_ready: true },
  { lecture: { id: "lecture-03", title: "Bayes", date: "2026-04-15" }, content_ready: true },
  { lecture: { id: "lecture-04", title: "Draft", date: null }, content_ready: false },
];

type Routes = { lectures?: unknown; queue?: unknown; newLectureIds?: string[] };

function mockApi({ lectures = lectureRows, queue = emptyQueue(), newLectureIds = [] }: Routes) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.endsWith("/open") && init?.method === "POST") {
      return json({
        course_id: course.id,
        lecture_id: "lecture-02",
        section_id: "risk",
        gate_id: "risk-check",
        gate_revision: "revision-1",
        prompt: "Apply risk to an unfamiliar hospital case.",
        stage: "due",
      });
    }
    if (url.endsWith(`/courses/${course.id}/visits`)) {
      return json({ course_id: course.id, new_lecture_ids: newLectureIds });
    }
    if (url.endsWith("/visits")) return new Response(null, { status: 204 });
    if (url.endsWith("/lectures")) return json(lectures);
    return json(queue);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderPage(tab: CourseTab, onOpenLecture = vi.fn(), onMaterials = vi.fn()) {
  renderWithI18n(
    <CoursePage
      course={course}
      learnerProfileState={profileState()}
      tab={tab}
      onMaterials={onMaterials}
      onOpenLecture={onOpenLecture}
      onSettings={vi.fn()}
      onTab={vi.fn()}
    />,
  );
  return { onOpenLecture, onMaterials };
}

describe("CoursePage", () => {
  it("explains the pending study plan before any lesson is published", async () => {
    mockApi({ lectures: [] });
    const { onMaterials } = renderPage("today");

    expect(
      await screen.findByText("Your study plan appears here after your materials are processed."),
    ).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Add materials" }));
    expect(onMaterials).toHaveBeenCalled();
  });

  it("lists published lessons with progress and records an opened lesson", async () => {
    const fetchMock = mockApi({ newLectureIds: ["lecture-03"] });
    const { onOpenLecture } = renderPage("lessons");

    expect(await screen.findByText("33% complete · 1 of 3 lectures")).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Draft" })).not.toBeInTheDocument();
    expect(within(row("Foundations")).getByText("Completed")).toBeVisible();
    expect(within(row("Risk")).getByText("1/3 checks")).toBeVisible();
    expect(await within(row("Bayes")).findByText("New")).toBeVisible();

    await userEvent.click(within(row("Bayes")).getByRole("button", { name: /open lecture 03/i }));

    expect(onOpenLecture).toHaveBeenCalledWith(
      expect.objectContaining({ id: "lecture-03" }),
      undefined,
    );
    await waitFor(() =>
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining("/courses/course-1/lectures/lecture-03/visits"),
        expect.objectContaining({ method: "POST" }),
      ),
    );
    expect(within(row("Bayes")).queryByText("New")).not.toBeInTheDocument();
  });

  it("opens the validated due review target from Today", async () => {
    const fetchMock = mockApi({ queue: dueQueue() });
    const { onOpenLecture } = renderPage("today");

    await userEvent.click(await screen.findByRole("button", { name: /open due review/i }));

    await waitFor(() =>
      expect(onOpenLecture).toHaveBeenCalledWith(expect.objectContaining({ id: "lecture-02" }), {
        review: expect.objectContaining({
          gate_id: "risk-check",
          prompt: "Apply risk to an unfamiliar hospital case.",
          section_id: "risk",
        }),
      }),
    );
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/review-queue/gates/lecture-02/risk-check/open"),
      expect.objectContaining({ method: "POST" }),
    );
  });
});

function row(title: string) {
  return screen.getByRole("heading", { name: title }).closest("article") as HTMLElement;
}

function emptyQueue() {
  return { course_id: course.id, items: [], upcoming: [] };
}

function dueQueue() {
  return {
    ...emptyQueue(),
    items: [
      {
        id: "gate:lecture-02:risk-check",
        kind: "gate_review",
        course_id: course.id,
        lecture_id: "lecture-02",
        lecture_title: "Risk",
        section_id: "risk",
        section_title: "Risk transfer",
        gate_id: "risk-check",
        gate_revision: "revision-1",
        due_at: "2026-08-08T10:00:00+00:00",
      },
    ],
  };
}

function profileState(): LearnerProfileState {
  return {
    profile: {
      onboarding_completed: true,
      preferences: {},
      global_notes: "",
      global_files: [],
      courses: [
        {
          course_id: course.id,
          memory: "",
          files: [],
          passed_lecture_ids: ["lecture-01"],
          lecture_progress: [
            { lecture_id: "lecture-01", passed_gates: 2, total_gates: 2 },
            { lecture_id: "lecture-02", passed_gates: 1, total_gates: 3 },
          ],
        },
      ],
    },
    loading: false,
    error: null,
    saveCalibration: vi.fn(),
    removePreference: vi.fn(),
    clearMemory: vi.fn(),
    refresh: vi.fn(),
  };
}

function json(value: unknown) {
  return new Response(JSON.stringify(value), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}
