import { useCallback, useEffect, useState } from "react";

import {
  clearLearnerMemory,
  getLearnerProfile,
  removeLearnerPreference,
  saveLearnerCalibration,
} from "./learnerProfileApi";
import type { LearnerProfile, LearningGoal } from "../shared/types";

import type { LearnerPersonalizationUpdate } from "./learnerPersonalization";

export type LearnerProfileState = {
  profile: LearnerProfile | null;
  loading: boolean;
  error: string | null;
  saveCalibration: (
    goal: LearningGoal | null,
    personalization?: LearnerPersonalizationUpdate,
  ) => Promise<void>;
  removePreference: (key: string) => Promise<void>;
  clearMemory: (courseId?: string) => Promise<void>;
  refresh: () => Promise<void>;
};

export function useLearnerProfile(enabled: boolean): LearnerProfileState {
  const [profile, setProfile] = useState<LearnerProfile | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    if (!enabled) return;
    setLoading(true);
    setError(null);
    try {
      setProfile(await getLearnerProfile());
    } catch (nextError) {
      setError(message(nextError));
    } finally {
      setLoading(false);
    }
  }, [enabled]);

  useEffect(() => {
    if (!enabled) {
      setLoading(false);
      setError(null);
      return;
    }
    if (profile) return;
    void refresh();
  }, [enabled, profile, refresh]);

  async function mutate(action: () => Promise<unknown>) {
    setLoading(true);
    setError(null);
    try {
      const result = await action();
      setProfile(result ? (result as LearnerProfile) : await getLearnerProfile());
    } catch (nextError) {
      setError(message(nextError));
      throw nextError;
    } finally {
      setLoading(false);
    }
  }

  return {
    profile,
    loading,
    error,
    saveCalibration: (goal, personalization) =>
      mutate(() => saveLearnerCalibration(goal, personalization)),
    removePreference: (key) => mutate(() => removeLearnerPreference(key)),
    clearMemory: (courseId) => mutate(() => clearLearnerMemory(courseId)),
    refresh,
  };
}

function message(error: unknown) {
  return error instanceof Error ? error.message : "Learning profile request failed.";
}
