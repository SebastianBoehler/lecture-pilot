import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

/** From the course list, open the test course's Lessons tab and its third lecture. */
export async function openLecture03(user: ReturnType<typeof userEvent.setup>, waitForState = true) {
  await user.click(await screen.findByRole("button", { name: /open machine learning basics/i }));
  await user.click(await screen.findByRole("tab", { name: /^lessons$/i }));
  await user.click(await screen.findByRole("button", { name: /open lecture 03/i }));
  // Allow the cold lazy lesson module to transform on constrained CI workers.
  if (waitForState) await screen.findByLabelText(/close tutor chat/i, {}, { timeout: 5_000 });
  else await screen.findByText("Checking your saved attempt before opening the lecture…");
}

export function soccerCanvasSection() {
  return {
    id: "student-soccer-bayes-example",
    title: "Soccer scouting example",
    source_ref: "student workspace",
    blocks: [
      {
        id: "student-soccer-bayes-example-p-1",
        type: "paragraph",
        text: "A scouting report is evidence that updates the posterior belief about a player fit.",
        items: [],
      },
      {
        id: "student-soccer-bayes-example-list",
        type: "list",
        items: ["Prior player fit", "Likelihood of report", "Decision risk of signing"],
      },
    ],
  };
}
