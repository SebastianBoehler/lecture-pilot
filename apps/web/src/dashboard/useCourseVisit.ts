import { useCallback, useEffect, useMemo, useState } from "react";

import { recordCourseVisit, recordLectureVisit } from "./studyApi";

type VisitSnapshot = { key: string; newLectureIds: string[] };

/** Records a course visit and tracks lectures published since the previous one. */
export function useCourseVisit(courseId: string) {
  const key = courseId;
  const [snapshot, setSnapshot] = useState<VisitSnapshot>({ key: "", newLectureIds: [] });

  useEffect(() => {
    if (!key) return;
    let active = true;
    recordCourseVisit(courseId)
      .then((visit) => {
        if (active && visit) setSnapshot({ key, newLectureIds: visit.new_lecture_ids });
      })
      // Badges are optional context; a failed visit must never block the dashboard.
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [courseId, key]);

  const markOpened = useCallback((lectureCourseId: string, lectureId: string) => {
    setSnapshot((current) => ({
      ...current,
      newLectureIds: current.newLectureIds.filter((id) => id !== lectureId),
    }));
    void recordLectureVisit(lectureCourseId, lectureId).catch(() => undefined);
  }, []);

  const newLectureIds = useMemo(
    () => new Set(snapshot.key === key ? snapshot.newLectureIds : []),
    [key, snapshot],
  );
  return { newLectureIds, markOpened };
}
