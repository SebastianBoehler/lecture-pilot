import { expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { allocation, attempt, entry, open, root } from "./testStudy";

it("offers one starting check from a batch and preserves the server's selected entry", async () => {
  const entries = Array.from({ length: 24 }, (_, i) => ({
    ...entry,
    kind: "placement",
    mode: "placement",
    text: { code: "placement", params: { title: "Topic " + i, step: i + 1, of: 24 } },
    entry_id: String(i),
    item_id: "i" + i,
    attempt_ids: [],
  }));
  const { click } = open(root, (url, method, body) => {
    if (url === "/study/today")
      return {
        courses: [
          {
            ...allocation,
            ready: true,
            phase: "placement",
            next_action: { kind: "entry", entry_id: "5" },
            entries,
          },
        ],
      };
    if (method === "POST")
      expect(body).toMatchObject({ entry_id: "5", item_id: "i5", mode: "placement" });
    return attempt;
  });
  await screen.findByText("Quick check 6 of 24");
  // the list numbers the checks the same way and never names their topic
  expect(screen.getByText("Quick check 1 of 24")).toBeVisible();
  expect(screen.queryByText(/Topic \d/)).toBeNull();
  expect(screen.queryAllByRole("button", { name: /Placement:/ })).toHaveLength(0);
  await click(/Start check/);
  expect(await screen.findByRole("group", { name: "Choose the slope" })).toBeVisible();
});
