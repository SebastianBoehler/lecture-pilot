import type { Locale } from "../i18n/i18nContext";
import { messages } from "../i18n/i18nMessages";
import type { GateReviewOpening } from "../dashboard/reviewQueueTypes";
import type { ChatMessage, Lecture, LessonPanelMode } from "../shared/types";

/** The tutor opens a due review with its prompt, otherwise with one default welcome. */
export function initialTutorMessages(
  locale: Locale = "en",
  review?: GateReviewOpening,
): ChatMessage[] {
  if (review) {
    return [{ id: `agent-review-${review.gate_id}`, role: "agent", content: review.prompt }];
  }
  return [{ id: "agent-welcome", role: "agent", content: messages[locale]["tutor.welcome"] }];
}

/** Phones open on the lecture itself; wider screens show the tutor beside it. */
export function defaultLessonPanel(): LessonPanelMode | null {
  const compact =
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(max-width: 860px)").matches;
  return compact ? null : "chat";
}

/** A lesson route starts from its lecture id until the backend lecture list arrives. */
export function placeholderLecture(lectureId: string): Lecture {
  return {
    id: lectureId,
    number: lectureId.replace(/^lecture-/, ""),
    title: "Lecture",
    date: null,
    contentReady: true,
  };
}
