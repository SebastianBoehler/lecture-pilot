import { expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { attempt, cid, grade, item, mock, open, reveal, root, submitted } from "./testStudy";

it("answers today's worksheet on screen when there is no printer", async () => {
  const sheet = {
    ...mock,
    kind: "worksheet",
    worksheet_id: "w",
    worked_example_ids: [],
    timed: false,
    ends_at: null,
  };
  const done = {
    ...submitted(mock),
    ...sheet,
    state: "submitted",
    submitted_at: mock.now,
    results: [{ ...attempt, reveal, grade, self_mark: "not_needed" }],
  };
  const puts: FormData[] = [];
  let handedIn = false;
  vi.stubGlobal("confirm", vi.fn().mockReturnValue(true));
  const { click, user } = open(root, (url, method, body) => {
    if (url === "/study/today")
      return {
        courses: [
          {
            course_id: cid,
            next_action: { kind: "entry", entry_id: "1" },
            ready: true,
            entries: [
              { entry_id: "1", text: { code: "mixed", params: { n: 1 } }, kind: "mixed" },
            ].map((e) => ({ ...e, mode: "mixed", item_ids: ["i"] })),
            messages: [],
            pending: [],
            displaced: [],
            uncovered: [],
          },
        ],
      };
    if (url === "/knowledge/concepts") return { concepts: [], edges: [] };
    if (url === "/study/today/worksheet") {
      expect(body).toMatchObject({ course_id: cid, delivery: "browser" });
      return { worksheet_id: "w" };
    }
    if (url === "/study/worksheets/w/answers/i" && method === "PUT") {
      puts.push(body as FormData);
      return { images: [], choice: "b" };
    }
    if (url === "/study/worksheets/w/submit") {
      handedIn = true;
      return done;
    }
    if (url === "/study/worksheets/w") return handedIn ? done : sheet;
  });
  await click("Answer today's set on screen");
  expect(await screen.findByRole("heading", { name: "Today's worksheet" })).toBeVisible();
  expect(screen.queryByRole("timer")).toBeNull();
  expect(screen.queryByText(/Print worksheet/)).toBeNull();
  await user.click(screen.getByRole("radio", { name: item.choices[1].text }));
  await waitFor(() => expect(puts[0]?.get("choice")).toBe("b"));
  await click("Review & finish");
  await click("Hand in worksheet");
  expect(await screen.findByRole("heading", { name: "Worksheet results" })).toBeVisible();
});
