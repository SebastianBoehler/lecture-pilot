import type { PracticeExamAnswers } from "./practiceExamTypes";

const PREFIX = "lecturepilot.practice-exam-draft.";

export function readPracticeExamDraft(courseId: string, examId: string): PracticeExamAnswers {
  try {
    const value = window.sessionStorage.getItem(key(courseId, examId));
    return value ? (JSON.parse(value) as PracticeExamAnswers) : {};
  } catch {
    return {};
  }
}

export function savePracticeExamDraft(
  courseId: string,
  examId: string,
  answers: PracticeExamAnswers,
) {
  try {
    window.sessionStorage.setItem(key(courseId, examId), JSON.stringify(answers));
  } catch {
    // A tab can still complete the exam if browser storage is unavailable.
  }
}

export function clearPracticeExamDraft(courseId: string, examId: string) {
  try {
    window.sessionStorage.removeItem(key(courseId, examId));
  } catch {
    // Nothing to clear when browser storage is unavailable.
  }
}

function key(courseId: string, examId: string) {
  return `${PREFIX}${encodeURIComponent(courseId)}.${examId}`;
}
