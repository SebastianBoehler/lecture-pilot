import { expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { cid, root, open, attempt } from "./testStudy";
const entry = {
  entry_id: "1",
  kind: "resume",
  attempt_id: "a",
  est_minutes: 4,
  reason: "Finish your previous answer",
};
const allocation = {
  course_id: cid,
  title: "ML",
  minutes: 15,
  entries: [entry],
  messages: ["Budget exceeded"],
  displaced: [{ kind: "review", reason: "Insufficient time" }],
  uncovered: [{ concept_id: "t", title: "Time series", exam_weight: 0.2 }],
};
it.each(["/", root])("shows the allocation, triage and resume at %s", async (path) => {
  const { click } = open(path, (url) => {
    if (url === "/study/today")
      return { date: "2026-12-10", total_minutes: 15, courses: [allocation] };
    if (url === "/study/attempts/a") return attempt;
  });
  expect(await screen.findByText("Insufficient time")).toBeVisible();
  expect(screen.getByText(/Time series/)).toBeVisible();
  expect(screen.getByText(/Finish your previous/)).toBeVisible();
  expect(screen.getByText("Budget exceeded")).toBeVisible();
  await click(/Resume/);
  expect(await screen.findByText("Choose the slope")).toBeVisible();
});
it("edits a nested role and explicitly reserves a single paper before ingest", async () => {
  const file = {
    path: "old/a b.pdf",
    role: "notes",
    page_count: 7,
    pages_extracted: 4,
    sealed: false,
    status: "ready",
    seal_decision_pending: false,
  };
  const requests: unknown[] = [];
  const { user, click } = open(root + "/materials", (path, method, body) => {
    if (path === "/materials") return { files: [], supported_uploads: [] };
    if (path === "/knowledge/status" || path === "/knowledge/ingest") {
      if (method === "POST") requests.push("start");
      return {
        files: [file],
        state: "idle",
        counts: {},
        warnings: [],
        steps: [],
        cost_usd_estimate: 0.32,
      };
    }
    if (path === "/knowledge/materials/old/a%20b.pdf" && method === "PATCH") {
      requests.push(body);
      return { ...Object.assign(file, body, { seal_decision_pending: requests.length === 1 }) };
    }
  });
  await user.selectOptions(await screen.findByLabelText(/Role/), "past_exam");
  expect(await screen.findByText(/only past exam/)).toBeVisible();
  await click("Seal paper");
  await click("Process materials");
  expect(requests).toEqual([{ role: "past_exam" }, { sealed: true }, "start"]);
});
