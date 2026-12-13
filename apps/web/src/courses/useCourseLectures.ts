import { useEffect, useState } from "react";

import { listLectures } from "../shared/courseApi";
import { errorMessage } from "../shared/errorMessage";
import type { Lecture } from "../shared/types";

/** The course's lessons in order; only lessons with a published canvas can be opened. */
export function useCourseLectures(courseId: string) {
  const [state, setState] = useState<{
    courseId: string;
    lectures: Lecture[] | null;
    error: string | null;
  }>({ courseId, lectures: null, error: null });

  useEffect(() => {
    let active = true;
    listLectures(courseId)
      .then((lectures) => {
        if (active) setState({ courseId, lectures, error: null });
      })
      .catch((reason: unknown) => {
        if (active) {
          setState({ courseId, lectures: [], error: errorMessage(reason, "Lessons failed.") });
        }
      });
    return () => {
      active = false;
    };
  }, [courseId]);

  const current = state.courseId === courseId ? state : { lectures: null, error: null };
  return {
    loading: current.lectures === null,
    error: current.error,
    lectures: (current.lectures ?? []).filter((lecture) => lecture.contentReady),
  };
}
