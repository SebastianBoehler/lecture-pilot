import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

import { getReviewQueue, openGateReview } from "./reviewQueueApi";
import type { CourseReviewQueue, GateReviewQueueItem } from "./reviewQueueTypes";

type Snapshot = {
  key: string;
  data: CourseReviewQueue | null;
  loading: boolean;
  error: string | null;
};

export function useReviewQueue(courseId: string) {
  const key = courseId;
  const [snapshot, setSnapshot] = useState<Snapshot>({
    key: "",
    data: null,
    loading: false,
    error: null,
  });
  const activeKey = useRef(key);
  const versions = useRef(new Map<string, number>());

  useLayoutEffect(() => {
    activeKey.current = key;
  }, [key]);

  const refresh = useCallback(async () => {
    if (activeKey.current !== key) return;
    if (!key) {
      setSnapshot({ key, data: null, loading: false, error: null });
      return;
    }
    const version = (versions.current.get(key) ?? 0) + 1;
    versions.current.set(key, version);
    setSnapshot((current) => ({
      key,
      data: current.key === key ? current.data : null,
      loading: true,
      error: null,
    }));
    try {
      const data = await getReviewQueue(courseId);
      if (activeKey.current === key && versions.current.get(key) === version) {
        setSnapshot({ key, data, loading: false, error: null });
      }
    } catch (error) {
      if (activeKey.current === key && versions.current.get(key) === version) {
        setSnapshot({
          key,
          data: null,
          loading: false,
          error: error instanceof Error ? error.message : "Review queue loading failed.",
        });
      }
    }
  }, [courseId, key]);

  useEffect(() => {
    const requestVersions = versions.current;
    void refresh();
    return () => {
      if (key) requestVersions.set(key, (requestVersions.get(key) ?? 0) + 1);
    };
  }, [key, refresh]);

  const open = useCallback(
    async (item: GateReviewQueueItem) => {
      if (activeKey.current !== key) return null;
      try {
        const opening = await openGateReview(item);
        if (activeKey.current !== key) return null;
        await refresh();
        return activeKey.current === key ? opening : null;
      } catch (error) {
        if (activeKey.current === key) {
          setSnapshot((current) => ({
            ...current,
            error: error instanceof Error ? error.message : "Gate review opening failed.",
          }));
        }
        return null;
      }
    },
    [key, refresh],
  );

  return useMemo(
    () => ({
      queue: snapshot.key === key ? snapshot.data : null,
      loading: snapshot.key === key && snapshot.loading,
      error: snapshot.key === key ? snapshot.error : null,
      refresh,
      open,
    }),
    [key, open, refresh, snapshot],
  );
}
