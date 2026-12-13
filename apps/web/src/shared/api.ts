import type {
  CanvasSection,
  CanvasSectionPlacement,
  ExamReadinessAnswer,
  ExamReadinessAttemptResult,
  ExamReadinessCheck,
} from "./types";
import { readApiError } from "./apiError";
import { resolveApiBaseUrl } from "./apiBaseUrl";

export { readApiError } from "./apiError";

type CanvasCommand = {
  type: "focus_section" | "highlight_span" | "open_artifact" | "append_section" | "update_section";
  section_id?: string | null;
  span_id?: string | null;
  highlight_text?: string | null;
  artifact_id?: string | null;
  section?: CanvasSection | null;
  placement?: CanvasSectionPlacement | null;
};

export type AgentTurnResult = {
  message: string;
  session_goal?: string | null;
  canvas_commands: CanvasCommand[];
  quality_gate?: {
    gate_id: string;
    gate_revision: string;
    status: "passed" | "needs_evidence";
    reason: string;
    evidence_ids: string[];
    missing_evidence_ids: string[];
  } | null;
  model: string;
};

export type AgentTurnInput = {
  course_id: string;
  lecture_id: string;
  message: string;
  checkpoint_gate_id?: string;
  camera_frame?: string;
  recall_publication_version?: number;
  canvas_state: {
    focused_section_id: string | null;
  };
  readiness_task_id?: string | null;
  /** UI language for backend-written learner text such as assessment results. */
  locale?: "en" | "de";
};

type AgentTurnStreamEvent =
  | { type: "activity"; tag: string }
  | { type: "result"; result: AgentTurnResult }
  | { type: "error"; message: string };

const apiBaseUrl = resolveApiBaseUrl(import.meta.env.PROD, import.meta.env.VITE_API_BASE_URL);

export function apiUrl(path: string): string {
  if (path.startsWith("http://") || path.startsWith("https://")) {
    return path;
  }
  return `${apiBaseUrl}${path.startsWith("/") ? path : `/${path}`}`;
}

async function sendAgentTurn(input: AgentTurnInput): Promise<AgentTurnResult> {
  const response = await fetch(`${apiBaseUrl}/agent/turn`, jsonPost(input));

  const payload = await response.json();
  if (!response.ok) {
    const detail = typeof payload.detail === "string" ? payload.detail : "Tutor turn failed.";
    throw new Error(detail);
  }

  return payload as AgentTurnResult;
}

export async function sendAgentTurnStream(
  input: AgentTurnInput,
  { onActivity }: { onActivity?: (tag: string) => void } = {},
): Promise<AgentTurnResult> {
  const response = await fetch(`${apiBaseUrl}/agent/turn/stream`, jsonPost(input));

  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(readApiError(payload, "Tutor stream failed."));
  }
  if (!response.body) {
    return sendAgentTurn(input);
  }

  return readAgentTurnStream(response.body, onActivity);
}

async function readAgentTurnStream(
  body: ReadableStream<Uint8Array>,
  onActivity?: (tag: string) => void,
): Promise<AgentTurnResult> {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalResult: AgentTurnResult | null = null;

  while (true) {
    const { done, value } = await reader.read();
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      finalResult = readAgentTurnStreamLine(line, onActivity) ?? finalResult;
    }
    if (done) {
      break;
    }
  }

  finalResult = readAgentTurnStreamLine(buffer, onActivity) ?? finalResult;
  if (!finalResult) {
    throw new Error("Tutor stream ended without a result.");
  }
  return finalResult;
}

function readAgentTurnStreamLine(line: string, onActivity?: (tag: string) => void) {
  if (!line.trim()) {
    return null;
  }
  const event = JSON.parse(line) as AgentTurnStreamEvent;
  if (event.type === "activity") {
    onActivity?.(event.tag);
    return null;
  }
  if (event.type === "error") {
    throw new Error(event.message);
  }
  return event.result;
}

export async function getExamReadinessCheck(courseId: string): Promise<ExamReadinessCheck> {
  const response = await fetch(apiUrl(`/courses/${courseId}/exam-readiness`));
  const payload = await response.json();
  if (!response.ok) throw new Error(readApiError(payload, "Exam readiness check loading failed."));
  return payload as ExamReadinessCheck;
}

export async function submitExamReadinessAttempt(
  courseId: string,
  answers: ExamReadinessAnswer[],
  feedbackLocale?: "en" | "de",
): Promise<ExamReadinessAttemptResult> {
  const response = await fetch(
    apiUrl(`/courses/${courseId}/exam-readiness/attempts`),
    jsonPost({ answers, feedback_locale: feedbackLocale }),
  );
  const payload = await response.json();
  if (!response.ok) throw new Error(readApiError(payload, "Exam readiness submission failed."));
  return payload as ExamReadinessAttemptResult;
}

/** A JSON POST request init. */
export function jsonPost(body: unknown, method = "POST"): RequestInit {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}
