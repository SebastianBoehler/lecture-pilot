import { useState } from "react";

import { recordQuizAnswer, type LearnerQuizAnswerResult } from "./quizAnswerApi";
import type { TutorMessageOptions } from "./canvasLearningActions";
import { useI18n } from "../i18n/i18n";
import { canonicalQuizId } from "./quizIdentity";
import type { CanvasBlock, Lecture } from "../shared/types";
import { errorMessage } from "../shared/errorMessage";

export function useCanvasLearningAttempts({
  courseId,
  lecture,
  openChat,
  onPracticeSubmitted,
  onSendMessage,
}: {
  courseId: string;
  lecture: Lecture;
  openChat: () => void;
  onPracticeSubmitted: (result: LearnerQuizAnswerResult) => void | Promise<void>;
  onSendMessage: (message: string, options?: TutorMessageOptions) => Promise<string | void>;
}) {
  const { t } = useI18n();
  const [coachingError, setCoachingError] = useState<string | null>(null);

  async function submitQuiz(
    block: CanvasBlock,
    answer: string,
    optionIndex: number,
    attemptId: string,
    publicationVersion: number,
  ) {
    const result = await recordQuizAnswer({
      courseId,
      lectureId: lecture.id,
      attemptId,
      blockId: canonicalQuizId(block),
      optionIndex,
      publicationVersion,
    });
    await onPracticeSubmitted(result);
    openChat();
    setCoachingError(null);
    void onSendMessage(quizAnswerMessage(block, answer, optionIndex)).catch((reason) => {
      setCoachingError(errorMessage(reason, t("quiz.coachingFailed")));
    });
    return result;
  }

  async function submitCheckpoint(gateId: string, sectionId: string, answer: string) {
    openChat();
    setCoachingError(null);
    await onSendMessage(answer, { checkpointGateId: gateId, focusedSectionId: sectionId });
  }

  return { coachingError, submitCheckpoint, submitQuiz };
}

function quizAnswerMessage(block: CanvasBlock, answer: string, optionIndex: number) {
  const letter = String.fromCharCode(65 + optionIndex);
  const prompt = block.text?.trim();
  const title = block.caption?.trim() || "retrieval quiz";
  return [
    `Retrieval quiz answer for "${title}": ${letter}. ${answer}`,
    prompt ? `Question: ${prompt}` : "",
  ]
    .filter(Boolean)
    .join("\n");
}
