import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { LearnerCourseFiles } from "./LearnerCourseFiles";
import { renderWithI18n } from "../test/renderWithI18n";

describe("LearnerCourseFiles", () => {
  it("lists personal files under the course title", () => {
    renderWithI18n(
      <LearnerCourseFiles
        courses={[
          {
            id: "ml-basics",
            title: "Machine Learning Basics",
            language: "en",
            exam_date: null,
            daily_minutes: null,
            exam_notes: null,
            material_count: 0,
          },
        ]}
        profiles={[
          {
            course_id: "ml-basics",
            memory: "",
            passed_lecture_ids: [],
            files: [
              { path: "summary.md", size_bytes: 12, content: "Summary" },
              { path: "notes.md", size_bytes: 10, content: "Notes" },
            ],
          },
          { course_id: "empty", memory: "", passed_lecture_ids: [], files: [] },
        ]}
      />,
    );

    expect(screen.getByText("Machine Learning Basics")).toBeInTheDocument();
    expect(screen.getByText("2 files")).toBeInTheDocument();
    expect(screen.queryByText("empty")).not.toBeInTheDocument();
  });
});
