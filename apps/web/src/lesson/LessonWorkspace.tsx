import { LessonPredictions } from "./LessonPredictions";
import { LessonSidebarResize, useLessonSidebarWidth } from "./LessonSidebarResize";
import { CheckpointDrafts } from "../canvas/CheckpointDrafts";
import { FocusedCheckpoint } from "./LearningEvidenceFlow";
import { CheckpointGuidanceContext } from "../canvas/CheckpointGuidance";
import { useCheckpointSupport } from "./useCheckpointSupport";
import { LessonControlRail } from "./LessonControlRail";
import { useEffect, useRef, useState } from "react";

import { useI18n } from "../i18n/i18n";
import { canvasWithPendingCheck } from "../canvas/canvasPendingCheck";
import { LessonCanvas } from "./LessonCanvas";
import { LessonAnnotations } from "./LessonAnnotations";
import { reconcileCanvasLearnerState, type PublishedCanvasView } from "./publishedCanvasView";
import { OutlinePanel } from "./LessonSidePanels";
import { scrollToCanvasAnchor } from "../canvas/canvasNavigation";
import type { LearnerQuizAnswerResult } from "../canvas/quizAnswerApi";
import type { TutorMessageOptions } from "../canvas/canvasLearningActions";
import type { LearnerLessonState } from "./learnerLessonStateTypes";
import { getRecallTarget } from "./recallTarget";
import { LessonInkPair } from "./LessonInkPair";
import { TutorDrawer } from "./TutorDrawer";
import { WorkspaceFilesPanel } from "./WorkspaceFilesPanel";
import { LessonToolbar } from "./LessonToolbar";
import type { WorkspaceResetSelection } from "./WorkspaceResetControl";
import { useCanvasLearningAttempts } from "../canvas/useCanvasLearningAttempts";
import type {
  CanvasDocument,
  ChatMessage,
  DocumentAnchorId,
  Lecture,
  LessonPanelMode,
  WorkspaceResource,
} from "../shared/types";

export function LessonWorkspace({
  lecture,
  courseId,
  canvasDocument,
  publishedCanvasView,
  canvasError,
  focusedSectionId,
  highlightedBlockId,
  highlightedText,
  messages,
  navigationVersion,
  panelMode,
  learnerState,
  learnerStateError,
  tutorModel,
  onSendMessage,
  onPracticeSubmitted,
  onTogglePanel,
  onResetWorkspace,
}: {
  lecture: Lecture;
  courseId: string;
  canvasDocument: CanvasDocument | null;
  publishedCanvasView: PublishedCanvasView | null;
  canvasError: string | null;
  focusedSectionId: string;
  highlightedBlockId: string | null;
  highlightedText: string | null;
  messages: ChatMessage[];
  navigationVersion: number;
  panelMode: LessonPanelMode | null;
  learnerState: LearnerLessonState | null;
  learnerStateError: string | null;
  tutorModel: string | null;
  onSendMessage: (message: string, options?: TutorMessageOptions) => Promise<string | void>;
  onPracticeSubmitted: (result: LearnerQuizAnswerResult) => void | Promise<void>;
  onTogglePanel: (mode: LessonPanelMode) => void;
  onResetWorkspace: (options: WorkspaceResetSelection) => Promise<void>;
}) {
  const { t } = useI18n();
  const layoutRef = useRef<HTMLElement>(null);
  const sidebar = useLessonSidebarWidth(layoutRef);
  const support = useCheckpointSupport(courseId, lecture.id, learnerState);
  const waitingForState = Boolean(
    publishedCanvasView &&
    canvasDocument &&
    (!support.state ||
      learnerStateError ||
      support.state.course_id !== courseId ||
      support.state.lecture_id !== lecture.id ||
      (publishedCanvasView &&
        support.state.publication_version !== publishedCanvasView.publication_version)),
  );
  const focused = waitingForState || support.state?.pending_check?.focus_required === true;
  const layoutClass = focused
    ? "lesson-layout is-focused"
    : panelMode
      ? "lesson-layout panel-open"
      : "lesson-layout";
  const [activeAnchorId, setActiveAnchorId] = useState<DocumentAnchorId | null>(null);
  const [outlinePulse, setOutlinePulse] = useState<{
    id: DocumentAnchorId;
    version: number;
  } | null>(null);
  const [selectedResource, setSelectedResource] = useState<WorkspaceResource | null>(null);
  const learningAttempts = useCanvasLearningAttempts({
    courseId,
    lecture,
    openChat: () => panelMode !== "chat" && onTogglePanel("chat"),
    onPracticeSubmitted,
    onSendMessage,
  });
  const inkLecture = { courseId, lectureId: lecture.id };
  const recallTarget = getRecallTarget(
    inkLecture,
    publishedCanvasView,
    focusedSectionId,
    activeAnchorId,
  );
  const [annotationRevision, setAnnotationRevision] = useState(0);
  const canvasLearnerState = reconcileCanvasLearnerState(publishedCanvasView, support.state);

  useEffect(() => {
    if (!outlinePulse) {
      return undefined;
    }
    const timeout = window.setTimeout(() => setOutlinePulse(null), 5000);
    return () => window.clearTimeout(timeout);
  }, [outlinePulse]);

  function jumpToAnchor(anchorId: DocumentAnchorId) {
    setActiveAnchorId(anchorId);
    setOutlinePulse((current) => ({ id: anchorId, version: (current?.version ?? 0) + 1 }));
    scrollToCanvasAnchor(anchorId);
  }

  function openWorkspaceResource(resource: WorkspaceResource) {
    selectWorkspaceResource(resource);
    if (panelMode !== "files") {
      onTogglePanel("files");
    }
  }

  function selectWorkspaceResource(resource: WorkspaceResource) {
    setSelectedResource(resource);
    if (!resource.sectionId) return;
    const targetId = resource.blockId ?? resource.sectionId;
    setActiveAnchorId(targetId);
    setOutlinePulse((current) => ({ id: targetId, version: (current?.version ?? 0) + 1 }));
    scrollToCanvasAnchor(targetId);
  }

  const lessonKey = `${courseId}:${lecture.id}:${publishedCanvasView?.publication_version}`;

  return (
    <CheckpointDrafts key={lessonKey} storageKey={`lecturepilot:drafts:${lessonKey}`}>
      <main
        ref={layoutRef}
        style={sidebar.style}
        className={`${layoutClass}${sidebar.dragging ? " is-resizing-sidebar" : ""}`}
      >
        <section className="lesson-main">
          <LessonToolbar
            lecture={lecture}
            resetDisabled={!canvasDocument}
            onReset={onResetWorkspace}
          />
          {canvasError ? <p className="form-error">{canvasError}</p> : null}
          {learnerStateError ? (
            <p className="form-error" role="alert">
              {learnerStateError}
            </p>
          ) : null}
          {canvasLearnerState.requiresReconciliation ? (
            <div className="form-error" role="alert">
              <p>{t("quiz.publicationChanged")}</p>
              <button type="button" onClick={() => window.location.reload()}>
                {t("quiz.reloadLecture")}
              </button>
            </div>
          ) : null}
          {learningAttempts.coachingError ? (
            <p className="form-error" role="alert">
              {learningAttempts.coachingError}
            </p>
          ) : null}
          {!canvasDocument && !canvasError ? (
            <p className="drawer-note">{t("lesson.loadingCanvas")}</p>
          ) : null}
          {waitingForState ? (
            <p role="status">{t("lesson.waitingForAttempt")}</p>
          ) : canvasDocument && focused && canvasLearnerState.currentLearnerState ? (
            <FocusedCheckpoint
              state={canvasLearnerState.currentLearnerState}
              document={canvasDocument}
              onSubmit={learningAttempts.submitCheckpoint}
              onHelp={support.requestHelp}
              busy={support.busy}
              error={support.error}
            />
          ) : canvasDocument ? (
            <LessonAnnotations
              key={lessonKey}
              courseId={courseId}
              lectureId={lecture.id}
              revision={navigationVersion + annotationRevision}
            >
              <LessonPredictions
                courseId={courseId}
                lectureId={lecture.id}
                publicationVersion={canvasLearnerState.publicationVersion}
                enabled={canvasDocument.sections.some((section) =>
                  section.blocks.some((block) => block.type === "prediction"),
                )}
              >
                <CheckpointGuidanceContext.Provider value={canvasLearnerState.currentLearnerState}>
                  <LessonCanvas
                    canvasDocument={canvasWithPendingCheck(
                      canvasDocument,
                      canvasLearnerState.currentLearnerState?.pending_check,
                    )}
                    focusedSectionId={focusedSectionId}
                    highlightedBlockId={highlightedBlockId}
                    highlightedText={highlightedText}
                    activeAnchorId={activeAnchorId}
                    navigationVersion={navigationVersion}
                    outlinePulseId={outlinePulse?.id ?? null}
                    outlinePulseVersion={outlinePulse?.version ?? 0}
                    quizStates={canvasLearnerState.quizStates}
                    publicationVersion={canvasLearnerState.publicationVersion}
                    onOpenResource={openWorkspaceResource}
                    onSubmitCheckpoint={learningAttempts.submitCheckpoint}
                    onSubmitQuizAnswer={learningAttempts.submitQuiz}
                  />
                </CheckpointGuidanceContext.Provider>
              </LessonPredictions>
            </LessonAnnotations>
          ) : null}
        </section>

        {!focused ? (
          <LessonControlRail panelMode={panelMode} onTogglePanel={onTogglePanel}>
            {panelMode ? <LessonSidebarResize sidebar={sidebar} /> : null}
          </LessonControlRail>
        ) : null}

        {!focused && publishedCanvasView ? <LessonInkPair lecture={inkLecture} /> : null}
        {!focused && panelMode === "chat" ? (
          <TutorDrawer
            key={JSON.stringify([courseId, lecture.id])}
            messages={messages}
            recallTarget={recallTarget}
            onRecallSaved={() => setAnnotationRevision((revision) => revision + 1)}
            model={tutorModel}
            sessionGoal={canvasLearnerState.currentLearnerState?.active_session_goal ?? null}
            onClose={() => onTogglePanel("chat")}
            onSendMessage={onSendMessage}
          />
        ) : null}
        {!focused && panelMode === "outline" ? (
          <OutlinePanel
            activeAnchorId={activeAnchorId ?? focusedSectionId}
            learnerState={canvasLearnerState.currentLearnerState}
            canvasDocument={canvasDocument}
            onClose={() => onTogglePanel("outline")}
            onJumpAnchor={jumpToAnchor}
          />
        ) : null}
        {!focused && panelMode === "files" ? (
          <WorkspaceFilesPanel
            canvasDocument={canvasDocument}
            selectedResource={selectedResource}
            onClose={() => onTogglePanel("files")}
            onSelectResource={selectWorkspaceResource}
          />
        ) : null}
      </main>
    </CheckpointDrafts>
  );
}
