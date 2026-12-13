import type { LearnerCourseProfile, Lecture } from "../shared/types";

export type LectureProgress = { completed: boolean; passed: number; total: number };

export type CourseProgress = {
  byLecture: Map<string, LectureProgress>;
  passed: number;
  total: number;
  percent: number;
};

export function courseProgress(
  lectures: Lecture[],
  profile: LearnerCourseProfile | undefined,
): CourseProgress {
  const passedIds = new Set(profile?.passed_lecture_ids ?? []);
  const counts = new Map(
    (profile?.lecture_progress ?? []).map((item) => [item.lecture_id, item] as const),
  );
  const byLecture = new Map<string, LectureProgress>();
  for (const lecture of lectures) {
    const count = counts.get(lecture.id);
    const completed = passedIds.has(lecture.id);
    if (!completed && !count) continue;
    byLecture.set(lecture.id, {
      completed,
      passed: count?.passed_gates ?? 0,
      total: count?.total_gates ?? 0,
    });
  }
  const passed = lectures.filter((lecture) => passedIds.has(lecture.id)).length;
  return {
    byLecture,
    passed,
    total: lectures.length,
    percent: lectures.length ? Math.round((passed / lectures.length) * 100) : 0,
  };
}
