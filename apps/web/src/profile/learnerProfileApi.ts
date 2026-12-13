import { apiRequest } from "../shared/apiRequest";
import type { LearnerProfile, LearningGoal } from "../shared/types";

import type { LearnerPersonalizationUpdate } from "./learnerPersonalization";

export async function getLearnerProfile(): Promise<LearnerProfile> {
  return profileRequest("/me/learning-profile");
}

export async function saveLearnerCalibration(
  learningGoal: LearningGoal | null,
  personalization?: LearnerPersonalizationUpdate,
): Promise<LearnerProfile> {
  return profileRequest("/me/learning-profile", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      learning_goal: learningGoal ?? undefined,
      onboarding_completed: true,
      personalization_setup_completed: personalization?.complete,
      background: personalization?.background,
      example_interests: personalization?.exampleInterests,
    }),
  });
}

export async function removeLearnerPreference(key: string): Promise<void> {
  await emptyProfileRequest(`/me/learning-profile/preferences/${encodeURIComponent(key)}`);
}

export async function clearLearnerMemory(courseId?: string): Promise<void> {
  const query = courseId ? `?course_id=${encodeURIComponent(courseId)}` : "";
  await emptyProfileRequest(`/me/learning-profile/memory${query}`);
}

async function profileRequest(path: string, init: RequestInit = {}): Promise<LearnerProfile> {
  const payload = await apiRequest(path, "Learning profile request failed.", init);
  if (!isLearnerProfile(payload)) throw new Error("Learning profile response was invalid.");
  return payload;
}

function isLearnerProfile(payload: unknown): payload is LearnerProfile {
  if (!payload || typeof payload !== "object") return false;
  const candidate = payload as Partial<LearnerProfile>;
  return (
    typeof candidate.onboarding_completed === "boolean" &&
    Array.isArray(candidate.courses) &&
    Array.isArray(candidate.global_files) &&
    Boolean(candidate.preferences && typeof candidate.preferences === "object") &&
    typeof candidate.global_notes === "string"
  );
}

async function emptyProfileRequest(path: string): Promise<void> {
  await apiRequest(path, "Learning profile update failed.", { method: "DELETE" });
}
