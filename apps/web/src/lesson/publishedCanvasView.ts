import { apiUrl, readApiError } from "../shared/api";
import type { LearnerLessonState, LearnerQuizState } from "./learnerLessonStateTypes";
import type { CanvasDocument } from "../shared/types";

export type PublishedCanvasView = {
  document: CanvasDocument;
  publication_version: number;
  learning_map_revision: string;
};

export async function getPublishedCanvasView(
  courseId: string,
  lectureId: string,
): Promise<PublishedCanvasView> {
  const response = await fetch(apiUrl(`/courses/${courseId}/lectures/${lectureId}/canvas`));
  const payload: unknown = await response.json();
  if (!response.ok) throw new Error(readApiError(payload, "Canvas loading failed."));
  if (!isPublishedCanvasView(payload, courseId, lectureId)) {
    throw new Error("Published canvas response is invalid.");
  }
  return payload;
}

export function isPublishedCanvasView(
  payload: unknown,
  courseId: string,
  lectureId: string,
): payload is PublishedCanvasView {
  if (!isRecord(payload)) return false;
  return (
    Number.isInteger(payload.publication_version) &&
    Number(payload.publication_version) >= 1 &&
    typeof payload.learning_map_revision === "string" &&
    /^[A-Za-z0-9][A-Za-z0-9._:-]{0,63}$/.test(payload.learning_map_revision) &&
    isCanvasDocument(payload.document, courseId, lectureId)
  );
}

export function reconcileCanvasLearnerState(
  view: PublishedCanvasView | null,
  learnerState: LearnerLessonState | null,
): {
  publicationVersion: number | null;
  quizStates: Record<string, LearnerQuizState>;
  currentLearnerState: LearnerLessonState | null;
  requiresReconciliation: boolean;
} {
  if (!view) {
    return {
      publicationVersion: null,
      quizStates: {},
      currentLearnerState: null,
      requiresReconciliation: false,
    };
  }
  const current = learnerState?.publication_version === view.publication_version;
  return {
    publicationVersion: view.publication_version,
    quizStates: current && learnerState ? learnerState.quiz_states : {},
    currentLearnerState: current ? learnerState : null,
    requiresReconciliation: learnerState !== null && !current,
  };
}

function isCanvasDocument(payload: unknown, courseId: string, lectureId: string) {
  if (!isRecord(payload)) return false;
  return (
    typeof payload.id === "string" &&
    payload.course_id === courseId &&
    payload.lecture_id === lectureId &&
    typeof payload.title === "string" &&
    ["latex", "markdown", "generated"].includes(String(payload.source_kind)) &&
    typeof payload.source_ref === "string" &&
    Array.isArray(payload.sections)
  );
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value && typeof value === "object" && !Array.isArray(value));
}
