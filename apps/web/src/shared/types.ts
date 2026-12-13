export type {
  CanvasBlock,
  CanvasComponentData,
  CanvasComponentFrame,
  CanvasComponentPoint,
  CanvasVisualAnnotation,
  CanvasVisualEdge,
  CanvasVisualNode,
  CanvasVisualSeries,
  CanvasDocument,
  CanvasSection,
  CanvasSectionPlacement,
  DocumentAnchorId,
} from "../canvas/canvasTypes";
export type { WorkspaceResource } from "../lesson/workspaceResourceTypes";

export type Theme = "light" | "dark";
export type LessonPanelMode = "chat" | "outline" | "files";
export type CourseLanguage = "de" | "en";

/** One studyable unit of a course; a date is optional metadata, never a lock. */
export type Lecture = {
  id: string;
  number: string;
  title: string;
  date: string | null;
  contentReady: boolean;
};

/** The owner's own course, as returned by `GET /courses`. */
export type Course = {
  id: string;
  title: string;
  language: CourseLanguage;
  exam_date: string | null;
  daily_minutes: number | null;
  exam_notes: string | null;
  material_count: number;
};

export type ExamReadinessQuestion = {
  id: string;
  kind: "multiple_choice" | "open_ended";
  lecture_id: string;
  lecture_title: string;
  section_id: string;
  section_title: string;
  prompt: string;
  options: string[];
  source_ref?: string | null;
};

type ExamReadinessCoverage = {
  lecture_id: string;
  lecture_title: string;
  question_count: number;
};

export type ExamReadinessCheck = {
  course_id: string;
  passing_score: number;
  published_lecture_count: number;
  coverage: ExamReadinessCoverage[];
  questions: ExamReadinessQuestion[];
};

export type ExamReadinessAnswer = {
  question_id: string;
  selected_index?: number | null;
  text?: string | null;
};
export type ExamReadinessQuestionResult = {
  question_id: string;
  kind: "multiple_choice" | "open_ended";
  lecture_id: string;
  section_id: string;
  answer_kind: "multiple_choice" | "open_ended";
  correct: boolean | null;
  selected_index?: number | null;
  correct_index?: number | null;
  status: "correct" | "incorrect" | "evaluated" | "needs_rubric_review";
  score?: number | null;
  feedback?: string | null;
};
type ExamReadinessGuidanceLevel = "challenge" | "standard" | "scaffolded";

type TutorScaffoldPolicy = {
  trigger: "readiness_task" | "conceptual" | "procedural" | "error" | "delayed_transfer";
  learner_stage: "novice" | "early_intermediate" | "late_intermediate";
  profile: "worked_example" | "faded_example" | "self_explanation" | "transfer";
  process_label:
    "shallow_lookup" | "scaffolded_reasoning" | "self_explanation" | "transfer_attempt";
  tutor_move: string;
  forbidden: string;
};

export type ExamRevisionTask = {
  id: string;
  question_id: string;
  kind: "review_wrong_mc" | "review_open_answer";
  status: "open" | "completed";
  guidance_level: ExamReadinessGuidanceLevel;
  lecture_id: string;
  lecture_title: string;
  section_id: string;
  section_title: string;
  prompt: string;
  source_ref?: string | null;
  rubric: string[];
  expected_evidence: string;
  next_action: string;
  scaffold_policy: TutorScaffoldPolicy;
};

export type ExamReadinessAttemptResult = {
  attempt_id?: string | null;
  created_at?: string | null;
  course_id: string;
  passing_score: number;
  score: number | null;
  guidance_level: ExamReadinessGuidanceLevel;
  results: ExamReadinessQuestionResult[];
  tasks: ExamRevisionTask[];
};

export type LearningGoal = "keep_up" | "understand_deeply" | "exam_preparation";

type LearnerFile = {
  path: string;
  size_bytes: number;
  content?: string | null;
};

export type LearnerCourseProfile = {
  course_id: string;
  memory: string;
  passed_lecture_ids: string[];
  lecture_progress?: { lecture_id: string; passed_gates: number; total_gates: number }[];
  files: LearnerFile[];
};

export type LearnerProfile = {
  onboarding_completed: boolean;
  personalization_setup_completed?: boolean;
  learning_goal?: LearningGoal | null;
  preferences: Record<string, unknown>;
  global_notes: string;
  global_files: LearnerFile[];
  courses: LearnerCourseProfile[];
};

export type ChatMessage = {
  id: string;
  role: "agent" | "user";
  content: string;
  cameraAttached?: boolean;
  recallAttempt?: boolean;
  isPending?: boolean;
  toolTags?: string[];
};
