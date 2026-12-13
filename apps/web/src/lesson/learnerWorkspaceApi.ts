import { apiUrl, jsonPost, readApiError } from "../shared/api";

export type LearnerWorkspaceResetOptions = {
  reset_canvas: boolean;
  reset_course_memory: boolean;
  reset_progress: boolean;
};

export type LearnerWorkspaceResetResult = LearnerWorkspaceResetOptions & {
  course_id: string;
  deleted_paths: number;
};

export async function resetLearnerWorkspace(
  courseId: string,
  options: LearnerWorkspaceResetOptions,
): Promise<LearnerWorkspaceResetResult> {
  const response = await fetch(
    apiUrl(`/courses/${courseId}/learner-workspace/reset`),
    jsonPost(options),
  );
  const payload = await response.json().catch(() => null);
  if (!response.ok) throw new Error(readApiError(payload, "Workspace reset failed."));
  return payload as LearnerWorkspaceResetResult;
}
