import { expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { attempt, grade, open, reveal, root, withheld } from "./testStudy";

it.each(["committed", "rated", "revealed", "graded"])(
  "locks tutor and voice at %s before the grade is available",
  async (stage) => {
    open(root + "/attempts/a", (url) =>
      url.endsWith("/grade")
        ? withheld
        : {
            ...attempt,
            stage,
            grade: withheld,
            reveal: stage === "revealed" || stage === "graded" ? reveal : null,
          },
    );
    expect(await screen.findByText(/Tutor and voice are locked/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Voice" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Expand tutor" })).toBeNull();
  },
);
it("puts the grade and correction hint before the reference, with the dock unlocked", async () => {
  open(root + "/attempts/a", () => ({
    ...attempt,
    stage: "done",
    grade,
    reveal,
    self_mark: "saved",
  }));
  const hint = await screen.findByText(grade.correction_hint);
  expect(
    hint.compareDocumentPosition(screen.getByText("Reference")) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
  expect(await screen.findByRole("button", { name: "Voice" })).toBeEnabled();
});
