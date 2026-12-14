import { it, expect } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { open, root, entry, allocation, attempt } from "./testStudy";
import { zone } from "./query";

it("starts an entry without a chosen item and lets the server pick it", async () => {
  const posted: unknown[] = [];
  const { click } = open(root, (url, method, body) => {
    if (url === "/study/today")
      return {
        courses: [
          {
            ...allocation,
            entries: [
              {
                ...entry,
                kind: "mixed",
                mode: "mixed",
                item_id: null,
                text: { code: "mixed", params: { n: 1 } },
              },
            ],
          },
        ],
      };
    if (method === "POST") posted.push(body);
    return attempt;
  });
  await click("Start practice");
  await waitFor(() => expect(posted).toHaveLength(1));
  expect(posted[0]).toMatchObject({ entry_id: "1", mode: "mixed" });
  expect(posted[0]).not.toHaveProperty("item_id");
});

it("explains a paused course, an unavoidable shortfall and early or overdue checks", async () => {
  const { user } = open(root, () => ({
    courses: [
      {
        ...allocation,
        next_action: null,
        waiting: { code: "paused" },
        deadline_risk: {
          capacity_minutes: 0,
          needed_minutes: 90,
          unavoidable: true,
          proposal: {
            kind: "add_minutes",
            minutes_per_day: 60,
            concept_ids: [],
            accept: { method: "POST", path: root + "/study/overrides", body: {} },
          },
        },
      },
    ],
  }));
  expect(await screen.findByText(/paused at 0 minutes/)).toBeVisible();
  expect(screen.getByRole("button", { name: "Change daily time" })).toBeVisible();
  await user.click(screen.getByRole("link", { name: "View proposal" }));
  expect(await screen.findByText(/not everything fits before the exam/)).toBeVisible();
});

it("shows when a review is early or overdue", async () => {
  open(root, () => ({
    courses: [
      {
        ...allocation,
        entries: [
          {
            ...entry,
            kind: "review",
            mode: "review",
            item_id: "i",
            text: { code: "review", params: { n: 1, overdue_days: 2 } },
          },
        ],
      },
    ],
  }));
  expect(await screen.findByText(/first planned 2 days ago/)).toBeVisible();
});

it("saves this device's timezone once when the plan uses another", async () => {
  const puts: unknown[] = [];
  open(root, (url, method, body) => {
    if (url === "/study/today") return { timezone: "Pacific/Chatham", courses: [allocation] };
    if (url === "/study/settings" && method === "GET")
      return { daily_minutes: 45, timezone: "Pacific/Chatham" };
    if (url === "/study/settings" && method === "PUT") {
      puts.push(body);
      return body;
    }
    return attempt;
  });
  await waitFor(() => expect(puts).toEqual([{ daily_minutes: 45, timezone: zone() }]));
});
it.each([
  [0, null],
  [3, "3 more wait under Keep going."],
])(
  "states the pass-first core as estimated and counts Keep going from more_available %i",
  async (more, waiting) => {
    open(root, () => ({
      courses: [
        {
          ...allocation,
          more_available: more,
          entries: [{ ...entry, kind: "mixed", mode: "mixed", item_id: "i" }],
          messages: [
            { code: "pass_first", params: { core: 65, share: 60, secured: 12, waiting: 4 } },
          ],
        },
      ],
    }));
    const note = await screen.findByText(/65 core topics, including their foundations/);
    expect(note).toHaveTextContent(/weighting is estimated/);
    expect(note).not.toHaveTextContent(/of the points/);
    expect(screen.queryByText(/4 other new topic/)).toBeNull();
    if (waiting) expect(note).toHaveTextContent(waiting);
    else expect(note).not.toHaveTextContent(/Keep going/);
  },
);
