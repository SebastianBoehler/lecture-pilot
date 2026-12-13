import { describe, expect, it } from "vitest";

import {
  clearPracticeExamDraft,
  readPracticeExamDraft,
  savePracticeExamDraft,
} from "./practiceExamDraft";

describe("practice exam tab drafts", () => {
  it("separates drafts by course and exam", () => {
    savePracticeExamDraft("course-1", "exam-1", { "q-01": { selected_index: 2 } });
    savePracticeExamDraft("course-1", "exam-2", { "q-01": { text: "second" } });

    expect(readPracticeExamDraft("course-1", "exam-1")).toEqual({
      "q-01": { selected_index: 2 },
    });
    expect(readPracticeExamDraft("course-2", "exam-1")).toEqual({});
  });

  it("clears one deleted exam without clearing another", () => {
    savePracticeExamDraft("course-1", "exam-1", { "q-01": { text: "one" } });
    savePracticeExamDraft("course-1", "exam-2", { "q-01": { text: "two" } });

    clearPracticeExamDraft("course-1", "exam-1");

    expect(readPracticeExamDraft("course-1", "exam-1")).toEqual({});
    expect(readPracticeExamDraft("course-1", "exam-2")).toEqual({ "q-01": { text: "two" } });
  });
});
