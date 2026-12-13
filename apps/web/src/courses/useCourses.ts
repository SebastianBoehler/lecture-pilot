import { useCallback, useEffect, useState } from "react";

import { listCourses } from "../shared/courseApi";
import { errorMessage } from "../shared/errorMessage";
import type { Course } from "../shared/types";

/** The owner's course list, shared by the home page, course pages and the profile. */
export function useCourses() {
  const [courses, setCourses] = useState<Course[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      setCourses(await listCourses());
      setError(null);
    } catch (reason) {
      setError(errorMessage(reason, "Courses could not be loaded."));
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  return {
    courses,
    error,
    refresh,
    upsert(course: Course) {
      setCourses((current) => [...(current ?? []).filter((item) => item.id !== course.id), course]);
    },
    remove(courseId: string) {
      setCourses((current) => (current ?? []).filter((item) => item.id !== courseId));
    },
  };
}

export type CoursesState = ReturnType<typeof useCourses>;
