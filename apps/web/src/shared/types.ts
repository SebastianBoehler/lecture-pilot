export type {
  CanvasBlock,
  CanvasComponentData,
  CanvasComponentFrame,
  CanvasComponentPoint,
  CanvasVisualAnnotation,
  CanvasVisualEdge,
  CanvasVisualNode,
  CanvasVisualSeries,
} from "../canvas/canvasTypes";

export type Theme = "light" | "dark";
export type CourseLanguage = "de" | "en";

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
