import { expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { open, root, allocation, entry } from "./testStudy";

it("links to an unfinished mock review without blocking the next practice", async () => {
  const { click } = open(root, (url) => {
    if (url === "/study/today")
      return {
        date: "2026-12-10",
        courses: [
          {
            ...allocation,
            entries: [entry],
            review_mock_ids: ["m"],
            next_action: { kind: "attempt", attempt_id: "a", entry_id: "1" },
          },
        ],
      };
  });
  expect(await screen.findByText(/Resume the attempt/)).toBeVisible();
  await click("Review mock exam");
  expect(location.pathname).toBe(root + "/mocks/m");
});
