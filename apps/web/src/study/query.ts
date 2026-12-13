import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { hasApiCode, apiRequest } from "../shared/apiRequest";
import { follow, study, write } from "./api";

import type { Mode, Plan } from "./types";
import type { Attempt } from "./attemptTypes";
import type { Go } from "../shell/appRoute";

export function useRead<T>(path: string, enabled = true) {
  return useQuery({
    queryKey: [path],
    enabled,
    queryFn: ({ signal }) => apiRequest<T>(path, "HTTP", { signal }),
  });
}

// A separate observer keeps intermediate job snapshots visible while pollUntil waits.
export function useJob<T>(path: string, pending: (value: T) => boolean, enabled = true) {
  const client = useQueryClient();
  const initial = useRead<T>(path, enabled);
  const active = enabled && !!initial.data && pending(initial.data);
  const job = useQuery({
    queryKey: [path, "poll"],
    enabled: active,
    gcTime: 0,
    queryFn: async ({ signal }) => {
      const update = (value: T) => client.setQueryData([path], value);
      const value = await follow(path, signal, pending, update);
      update(value);
      return value;
    },
  });
  return {
    ...initial,
    error: initial.error ?? (active ? job.error : null),
    refetch: active ? job.refetch : initial.refetch,
  };
}
export function gradePending({ grade }: Attempt) {
  return grade?.status === "pending" && !grade.withheld;
}

export function browserGradesPending(results: Attempt[] | null | undefined) {
  return !results?.length || results.some((a) => !a.grade || gradePending(a));
}

export function useConfidenceGate(path: string) {
  const client = useQueryClient();
  return (error: Error) => {
    if (!hasApiCode(error, 409, "confidence_required")) return;
    client.setQueryData<Attempt>(
      [path],
      (a) =>
        a && {
          ...a,
          stage: "committed",
          confidence: null,
          reveal: null,
          grade: null,
          correction: null,
          correction_allowed: false,
        },
    );
  };
}

export function useIssue(cid: string, go: Go) {
  return useMutation({
    // With an entry_id the server picks the entry's next untried item when item_id is absent.
    mutationFn: (
      input: { mode: Exclude<Mode, "mock" | "sealed_mock" | "worksheet"> } & (
        { item_id: string; entry_id?: string } | { item_id?: string; entry_id: string }
      ),
    ) =>
      write<Attempt>(study(cid) + "/attempts", {
        ...input,
        timezone: input.entry_id ? zone() : undefined,
      }),
    onSuccess: (a) => go({ view: "attempt", courseId: cid, attemptId: a.attempt_id }),
  });
}

export function zone() {
  return Intl.DateTimeFormat().resolvedOptions().timeZone;
}
type StudySettings = { daily_minutes: number; timezone: string };
// The server plans in the saved settings timezone; keep it in step with this device once.
export function usePlan() {
  const timezone = zone();
  const path = "/study/today?" + new URLSearchParams({ timezone });
  const plan = useRead<Plan>(path);
  const client = useQueryClient();
  const synced = useRef(false);
  const saved = plan.data?.timezone;
  useEffect(() => {
    if (!saved || saved === timezone || synced.current) return;
    synced.current = true;
    void apiRequest<StudySettings>("/study/settings", "HTTP")
      .then((settings) => write("/study/settings", { ...settings, timezone }, "PUT"))
      .then(() => client.invalidateQueries())
      .catch(() => undefined); // the plan stays usable in the saved timezone
  }, [saved, timezone, client]);
  return plan;
}
