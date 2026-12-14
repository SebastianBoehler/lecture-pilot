import { it, expect } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { open, root, entry, allocation, attempt, cid } from "./testStudy";

it("asks the server for more and issues only the selected entry", async () => {
  const { click, fetch } = open(root, (url, method, body) => {
    if (url === "/study/today")
      return {
        courses: [
          { ...allocation, next_action: { kind: "entry", entry_id: "n", beyond_today: true } },
        ],
      };
    if (url === "/study/today/more") {
      expect(body).toMatchObject({ course_id: cid, minutes: 30 });
      return {
        entries: [
          {
            ...entry,
            kind: "mixed",
            mode: "mixed",
            text: { code: "mixed", params: { n: 2 } },
            item_id: "i",
            entry_id: "n",
          },
        ],
        available: 2,
      };
    }
    if (method === "POST") expect(body).toMatchObject({ entry_id: "n", item_id: "i" });
    return attempt;
  });
  await click("Keep going");
  expect(await screen.findByText(/Mixed problem 2/)).toBeVisible();
  expect(fetch.mock.calls.some(([url]) => url.endsWith("/attempts"))).toBe(false);
  await click("Start practice");
  await screen.findByText("Commit answer");
});
it("renders a waiting state and applies the exact deadline proposal once", async () => {
  const request = { kind: "set_course_minutes", value: 27 };
  let applied = 0;
  const { click, user } = open(root, (url, method, body) => {
    if (method === "POST") {
      expect(url).toBe("/study/overrides");
      expect(body).toEqual(request);
      applied++;
      return null;
    }
    return {
      courses: [
        {
          ...allocation,
          next_action: null,
          waiting: { code: "next_check", on: "2030-01-21" },
          deadline_risk: applied
            ? null
            : {
                capacity_minutes: 50,
                needed_minutes: 80,
                proposal: {
                  kind: "add_minutes",
                  minutes_per_day: 12,
                  concept_ids: [],
                  accept: { method: "POST", path: root + "/study/overrides", body: request },
                },
              },
        },
      ],
    };
  });
  expect(await screen.findByText(/Your next check is on/)).toBeVisible();
  expect(screen.queryByText("Start practice")).toBeNull();
  await user.click(screen.getByRole("link", { name: "View proposal" }));
  await click(/Add 12 min per day/);
  await waitFor(() => expect(screen.queryByText(/Add 12 min/)).toBeNull());
  expect(applied).toBe(1);
});
it("keeps warm-up topics hidden and omits the private planner reason", async () => {
  open(root, () => ({
    courses: [
      {
        ...allocation,
        reentry: { days_away: 4, concept_ids: ["hidden"], remaining: ["hidden"] },
        entries: [
          {
            ...entry,
            kind: "reentry",
            mode: "review",
            text: { code: "reentry", params: { n: 1 } },
            reason: "SECRET",
            item_id: "i",
          },
        ],
      },
    ],
  }));
  expect(await screen.findByText(/4 days away/)).toBeVisible();
  expect(screen.queryByText(/SECRET|hidden/)).toBeNull();
});
it("starts writing the next three planned lessons while the learner works", async () => {
  const lesson = (n: number) => ({
    ...entry,
    entry_id: `l${n}`,
    kind: "learn",
    item_id: `i${n}`,
    concept_ids: [`k${n}`],
    text: { code: "learn_lesson", params: { title: `Topic ${n}` } },
  });
  const { fetch } = open(root, (url) => {
    if (url === "/study/today")
      return {
        courses: [
          {
            ...allocation,
            entries: [lesson(1), lesson(2), lesson(3), lesson(4)],
            next_action: { kind: "entry", entry_id: "l1", beyond_today: false },
          },
        ],
      };
    if (url.startsWith("/lessons/")) return new Response("{}", { status: 202 });
  });
  await waitFor(() => {
    const asked = fetch.mock.calls
      .map(([url]) => String(url))
      .filter((u) => u.includes("/lessons/"));
    expect(asked.map((u) => u.split("/lessons/")[1])).toEqual(["k1", "k2", "k3"]);
  });
});
