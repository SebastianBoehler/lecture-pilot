import { apiUrl } from "../shared/api";
import { readApiError } from "../shared/apiError";
import {
  isTransientPollResponse,
  pollUntil,
  PollTimeoutError,
  retryAfterMs,
  type PollStep,
} from "../shared/polling";
import type {
  PracticeExam,
  PracticeExamGenerationInput,
  PracticeExamGenerationStatus,
  PracticeExamSolutionSheet,
} from "./practiceExamTypes";

export async function listPracticeExams(courseId: string) {
  return requestJson<PracticeExam[]>(`/courses/${courseId}/practice-exams`);
}

const EXAM_POLL_FIRST_MS = 3_000;
const EXAM_POLL_MAX_MS = 10_000;
const EXAM_POLL_TIMEOUT_MS = 16 * 60 * 1000;

export async function generatePracticeExam(
  courseId: string,
  input: PracticeExamGenerationInput,
  idempotencyKey: string,
  signal?: AbortSignal,
) {
  const result = await requestJson<PracticeExam | PracticeExamGenerationStatus>(
    `/courses/${courseId}/practice-exam-generations`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey },
      body: JSON.stringify(input),
      signal,
    },
  );
  if (!("status" in result)) return result;
  let status = result;
  if (status.status === "running") {
    try {
      status = await pollUntil({
        initialDelayMs: EXAM_POLL_FIRST_MS,
        maxDelayMs: EXAM_POLL_MAX_MS,
        timeoutMs: EXAM_POLL_TIMEOUT_MS,
        signal,
        poll: (pollSignal) => pollGenerationStatus(courseId, idempotencyKey, pollSignal),
      });
    } catch (error) {
      if (!(error instanceof PollTimeoutError)) throw error;
    }
  }
  if (status.status === "completed" && status.exam_id) {
    return requestJson<PracticeExam>(`/courses/${courseId}/practice-exams/${status.exam_id}`, {
      signal,
    });
  }
  throw new Error(
    status.status === "running"
      ? "Practice exam generation is still running. Retry to check the same job."
      : "Practice exam generation failed. Please retry.",
  );
}

async function pollGenerationStatus(
  courseId: string,
  idempotencyKey: string,
  signal: AbortSignal | undefined,
): Promise<PollStep<PracticeExamGenerationStatus>> {
  const response = await fetch(apiUrl(`/courses/${courseId}/practice-exam-generations/status`), {
    headers: { "Idempotency-Key": idempotencyKey },
    signal,
  });
  if (isTransientPollResponse(response)) {
    return { done: false, retryAfterMs: retryAfterMs(response) };
  }
  const payload = await response.json().catch(() => null);
  if (!response.ok) throw new Error(readApiError(payload, "Practice exam request failed."));
  const status = payload as PracticeExamGenerationStatus;
  return status.status === "running" ? { done: false } : { done: true, value: status };
}

export async function practiceExamGenerationStatus(courseId: string, idempotencyKey: string) {
  return requestJson<PracticeExamGenerationStatus>(
    `/courses/${courseId}/practice-exam-generations/status`,
    { headers: { "Idempotency-Key": idempotencyKey } },
  );
}

export async function deletePracticeExam(courseId: string, examId: string) {
  await requestJson(`/courses/${courseId}/practice-exams/${examId}`, {
    method: "DELETE",
  });
}

export async function downloadPracticeExamPdf(courseId: string, examId: string) {
  const response = await fetch(apiUrl(`/courses/${courseId}/practice-exams/${examId}/pdf`), {});
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(readApiError(payload, "PDF download failed."));
  }
  return response.blob();
}

export async function loadPracticeExamSolutions(courseId: string, examId: string) {
  return requestJson<PracticeExamSolutionSheet>(
    `/courses/${courseId}/practice-exams/${examId}/solutions`,
  );
}

export async function downloadPracticeExamSolutionPdf(courseId: string, examId: string) {
  const response = await fetch(
    apiUrl(`/courses/${courseId}/practice-exams/${examId}/solutions/pdf`),
    {},
  );
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(readApiError(payload, "Solution PDF download failed."));
  }
  return response.blob();
}

async function requestJson<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(apiUrl(path), init);
  const payload = await response.json().catch(() => null);
  if (!response.ok) throw new Error(readApiError(payload, "Practice exam request failed."));
  return payload as T;
}
