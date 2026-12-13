import { useCallback, useEffect, useEffectEvent, useRef, useState } from "react";

import { sendAgentTurnStream } from "../shared/api";
import { listLectures } from "../shared/courseApi";
import { appendLiveToolTag, completePendingTutorMessage, pendingTutorMessage } from "./agentTurnUi";
import { defaultLessonPanel, initialTutorMessages, placeholderLecture } from "./lessonDefaults";
import { routePath, type AppRoute } from "../shell/appRoute";
import type { TutorMessageOptions } from "../canvas/canvasLearningActions";
import type { Locale } from "../i18n/i18n";
import { resetLearnerWorkspace } from "./learnerWorkspaceApi";
import * as publishedCanvas from "./publishedCanvasView";
import type { GateReviewOpening } from "../dashboard/reviewQueueTypes";
import {
  applyTutorSections,
  emptyCanvasNavigation,
  navigateForTutorCommands,
} from "./tutorCanvasCommands";
import { useLessonState } from "./useLessonState";
import type { WorkspaceResetSelection } from "./WorkspaceResetControl";
import type { CanvasDocument, ChatMessage, Lecture, LessonPanelMode } from "../shared/types";

type LessonSessionOptions = {
  route: AppRoute;
  enabled: boolean;
  locale: Locale;
  navigate: (path: string, options?: { replace?: boolean }) => void;
};

const lessonKey = (courseId: string, lectureId: string) => `${courseId}:${lectureId}`;

/** Owns the open lecture: its canvas, tutor conversation and learner state. */
export function useLessonSession({ route, enabled, locale, navigate }: LessonSessionOptions) {
  const lessonRoute = route.view === "lesson" ? route : null;
  const [courseId, setCourseId] = useState(() => lessonRoute?.courseId ?? "");
  const [lecture, setLecture] = useState<Lecture | null>(() =>
    lessonRoute ? placeholderLecture(lessonRoute.lectureId) : null,
  );
  const loadedLesson = useRef<string | null>(null);
  const [panelMode, setPanelMode] = useState<LessonPanelMode | null>(() =>
    lessonRoute ? defaultLessonPanel() : null,
  );
  const [canvasDocument, setCanvasDocument] = useState<CanvasDocument | null>(null);
  const [publishedCanvasView, setPublishedCanvasView] =
    useState<publishedCanvas.PublishedCanvasView | null>(null);
  const [canvasError, setCanvasError] = useState<string | null>(null);
  const [navigation, setNavigation] = useState(emptyCanvasNavigation);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [lastTutorModel, setLastTutorModel] = useState<string | null>(null);
  const lessonState = useLessonState({
    courseId,
    lectureId: lecture?.id ?? "",
    enabled: enabled && Boolean(lecture),
  });

  function focusCanvas(focusedSectionId: string, highlightedBlockId: string | null = null) {
    setNavigation((current) => ({
      focusedSectionId,
      highlightedBlockId,
      highlightedText: null,
      version: current.version + 1,
    }));
  }

  const openLecture = useCallback(
    async (
      nextCourseId: string,
      nextLecture: Lecture,
      { review, focusSectionId, updateRoute = true }: OpenLectureOptions = {},
    ) => {
      loadedLesson.current = lessonKey(nextCourseId, nextLecture.id);
      if (updateRoute) {
        navigate(routePath({ view: "lesson", courseId: nextCourseId, lectureId: nextLecture.id }));
      }
      setCourseId(nextCourseId);
      setLecture(nextLecture);
      setPanelMode(defaultLessonPanel());
      setCanvasDocument(null);
      setPublishedCanvasView(null);
      setCanvasError(null);
      focusCanvas(review?.section_id ?? "", review?.gate_id ?? null);
      setMessages(initialTutorMessages(locale, review));
      setLastTutorModel(null);

      try {
        const view = await publishedCanvas.getPublishedCanvasView(nextCourseId, nextLecture.id);
        setPublishedCanvasView(view);
        setCanvasDocument(view.document);
        const searched = view.document.sections.find((section) => section.id === focusSectionId);
        if (!review && searched) {
          // Section anchors share the canvas id space; targeting one scrolls a search hit into view.
          focusCanvas(searched.id, searched.id);
        } else {
          const focusedSectionId = review?.section_id ?? view.document.sections[0]?.id ?? "";
          setNavigation((current) => ({ ...current, focusedSectionId }));
        }
      } catch (error) {
        setCanvasError(error instanceof Error ? error.message : "Canvas loading failed.");
      }
    },
    [locale, navigate],
  );

  const restoreLessonRoute = useEffectEvent(
    async (nextRoute: Extract<AppRoute, { view: "lesson" }>) => {
      try {
        const lectures = await listLectures(nextRoute.courseId);
        const nextLecture = lectures.find((item) => item.id === nextRoute.lectureId);
        if (!nextLecture) throw new Error("This lecture could not be found.");
        await openLecture(nextRoute.courseId, nextLecture, { updateRoute: false });
      } catch (error) {
        loadedLesson.current = null;
        setCanvasError(error instanceof Error ? error.message : "Canvas loading failed.");
      }
    },
  );

  useEffect(() => {
    if (route.view !== "lesson") return;
    const key = lessonKey(route.courseId, route.lectureId);
    if (loadedLesson.current === key) return;
    loadedLesson.current = key;
    void restoreLessonRoute(route);
  }, [route]);

  async function sendTutorMessage(message: string, messageOptions: TutorMessageOptions = {}) {
    if (!lecture) throw new Error("Open a lecture before asking the tutor.");
    const timestamp = Date.now();
    const userMessageId = `user-${timestamp}`;
    const pendingMessageId = `agent-pending-${timestamp}`;
    setMessages((current) => [
      ...current,
      {
        id: userMessageId,
        role: "user",
        content: message,
        cameraAttached: Boolean(
          messageOptions.cameraFrame && !messageOptions.recallPublicationVersion,
        ),
        recallAttempt: Boolean(messageOptions.recallPublicationVersion),
      },
      pendingTutorMessage(pendingMessageId),
    ]);
    let result;
    try {
      result = await sendAgentTurnStream(
        {
          course_id: courseId,
          lecture_id: lecture.id,
          message,
          checkpoint_gate_id: messageOptions.checkpointGateId,
          camera_frame: messageOptions.cameraFrame,
          recall_publication_version: messageOptions.recallPublicationVersion,
          canvas_state: {
            focused_section_id:
              messageOptions.focusedSectionId ?? (navigation.focusedSectionId || null),
          },
          locale,
        },
        {
          onActivity: (tag) => {
            setMessages((current) => appendLiveToolTag(current, pendingMessageId, tag));
          },
        },
      );
    } catch (error) {
      setMessages((current) =>
        current.filter((item) => item.id !== userMessageId && item.id !== pendingMessageId),
      );
      throw error;
    }
    setLastTutorModel(result.model);
    setCanvasDocument((current) => applyTutorSections(current, result.canvas_commands));
    setNavigation((current) => navigateForTutorCommands(current, result.canvas_commands));
    setMessages((current) => completePendingTutorMessage(current, pendingMessageId, result));
    await lessonState.applyTutorResult(result);
    return result.message;
  }

  async function resetWorkspace(selection: WorkspaceResetSelection) {
    if (!lecture) return;
    await resetLearnerWorkspace(courseId, selection);
    const view = await publishedCanvas.getPublishedCanvasView(courseId, lecture.id);
    setPublishedCanvasView(view);
    setCanvasDocument(view.document);
    setCanvasError(null);
    setNavigation((current) => ({
      ...current,
      focusedSectionId: view.document.sections[0]?.id ?? "",
      highlightedBlockId: null,
      highlightedText: null,
    }));
    setMessages(initialTutorMessages(locale));
    setLastTutorModel(null);
    await lessonState.refresh();
    setNavigation((current) => ({ ...current, version: current.version + 1 }));
  }

  return {
    canvasDocument,
    canvasError,
    courseId,
    lastTutorModel,
    lecture,
    lessonState,
    messages,
    navigation,
    panelMode,
    publishedCanvasView,
    openLecture,
    resetWorkspace,
    sendTutorMessage,
    setPanelMode,
  };
}

type OpenLectureOptions = {
  review?: GateReviewOpening;
  focusSectionId?: string;
  updateRoute?: boolean;
};

export type LessonSession = ReturnType<typeof useLessonSession>;
