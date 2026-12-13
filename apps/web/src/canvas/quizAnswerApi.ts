import { apiUrl, jsonPost } from "../shared/api";
import { readApiError } from "../shared/apiError";

export type LearnerQuizAnswerResult = {
  block_id: string;
  selected_index: number;
  correct: boolean | null;
  publication_version: number;
  attempt_index: number;
  first_attempt_correct: boolean | null;
  latest_outcome: "correct" | "incorrect" | "unscored";
  correction_state: "not_needed" | "needed" | "corrected";
  feedback: string;
};

export class StaleQuizPublicationError extends Error {}

type QuizAnswerPayloadInput = {
  attemptId: string;
  blockId: string;
  optionIndex: number;
  publicationVersion: number;
};

export async function recordQuizAnswer(
  input: QuizAnswerPayloadInput & { courseId: string; lectureId: string },
) {
  const response = await fetch(
    apiUrl(`/courses/${input.courseId}/lectures/${input.lectureId}/analytics/quiz-answer`),
    jsonPost(quizAnswerPayload(input)),
  );
  const payload = await response.json();
  if (!response.ok) throw quizSubmissionError(response.status, payload);
  return payload as LearnerQuizAnswerResult;
}

export function quizAnswerPayload(input: QuizAnswerPayloadInput) {
  return {
    attempt_id: input.attemptId,
    block_id: input.blockId,
    option_index: input.optionIndex,
    publication_version: input.publicationVersion,
  };
}

export function quizSubmissionError(status: number, payload: unknown): Error {
  const detail = (payload as { detail?: unknown })?.detail;
  if (
    status === 409 &&
    detail &&
    typeof detail === "object" &&
    (detail as { code?: unknown }).code === "stale_quiz_publication" &&
    typeof (detail as { message?: unknown }).message === "string"
  ) {
    return new StaleQuizPublicationError((detail as { message: string }).message);
  }
  return new Error(readApiError(payload, "Quiz answer recording failed."));
}
