import { apiUrl } from "../shared/api";
import { readApiError } from "../shared/apiError";
import type { PracticeExamAnswers } from "./practiceExamTypes";

export type PracticeAttempt = {
  id: string;
  exam_id: string;
  course_id: string;
  created_at: string;
  answers: PracticeExamAnswers;
  assessment: "ungraded";
  assistance: "unknown";
};

async function request<T>(
  courseId: string,
  examId: string,
  options: RequestInit = {},
  suffix = "",
): Promise<T> {
  const response = await fetch(
    apiUrl(
      `/courses/${encodeURIComponent(courseId)}/practice-exams/${encodeURIComponent(examId)}/attempts${suffix}`,
    ),
    {
      ...options,
      headers: { "Content-Type": "application/json" },
    },
  );
  const payload = await response.json().catch(() => null);
  if (!response.ok) throw new Error(readApiError(payload, "Could not access saved attempts."));
  return payload as T;
}

export const listPracticeAttempts = (courseId: string, examId: string) =>
  request<PracticeAttempt[]>(courseId, examId);
export const savePracticeAttempt = (
  courseId: string,
  examId: string,
  submission: { id: string; answers: PracticeExamAnswers },
) =>
  request<PracticeAttempt>(courseId, examId, {
    method: "POST",
    body: JSON.stringify(submission),
  });
export const deletePracticeAttempt = (courseId: string, examId: string, id: string) =>
  request<{ deleted: boolean }>(
    courseId,
    examId,
    { method: "DELETE" },
    `/${encodeURIComponent(id)}`,
  );
