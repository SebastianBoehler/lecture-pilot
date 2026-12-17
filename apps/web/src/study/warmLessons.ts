import { useEffect } from "react";
import { apiRequest, hasApiCode } from "../shared/apiRequest";
import { course, id } from "./api";
import type { Entry } from "./types";

/** Lessons asked for in this tab, so each is requested at most once. */
const asked = new Set<string>();
export const WARM_LESSONS = 3;

/** Start writing the lessons of the next planned topics while the learner works, so a
 * checked lesson is ready when it is opened (writing and checking takes a minute or two). A read starts the generation (202) or returns the
 * stored lesson; under exam conditions it is refused, which is ignored here. */
export function useWarmLessons(cid: string, entries: Entry[]) {
  const concepts = entries
    .filter((e) => e.kind === "lesson" || e.text.code === "learn_lesson")
    .map((e) => e.concept_ids[0])
    .filter(Boolean)
    .slice(0, WARM_LESSONS);
  const key = concepts.join(" ");
  useEffect(() => {
    for (const concept of key ? key.split(" ") : []) {
      const path = course(cid) + "/lessons/" + id(concept);
      if (asked.has(path)) continue;
      asked.add(path);
      apiRequest(path, "HTTP").catch((error) => {
        // A failed generation needs an explicit regenerate, not another background GET.
        if (!hasApiCode(error, 502, "lesson_failed")) asked.delete(path);
      });
    }
  }, [cid, key]);
}
