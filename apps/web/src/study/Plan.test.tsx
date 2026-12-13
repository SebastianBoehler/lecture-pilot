import { expect, it, vi } from "vitest";
import { screen } from "@testing-library/react";
import { cid, root, open, attempt } from "./testStudy";
const entry = {
  entry_id: "1",
  kind: "resume",
  attempt_ids: ["a"],
  item_ids: ["i"],
  concept_ids: ["c"],
  label: "Resume this problem",
  public_reason: "Finish your previous answer",
  est_minutes: 4,
  reason: "SECRET method",
  hide_method_title: true,
};
const allocation = {
  course_id: cid,
  title: "ML",
  minutes: 15,
  entries: [entry],
  messages: ["Budget exceeded"],
  pending: [],
  displaced: [
    {
      entry: {
        ...entry,
        kind: "review",
        label: "Mixed review",
        public_reason: "Insufficient time",
      },
      reason: "SECRET error",
    },
  ],
  uncovered: [{ concept_id: "t", title: "Time series", exam_weight: 0.2 }],
};
it.each(["/", root])("shows the allocation, triage and resume at %s", async (path) => {
  const { click } = open(path, (url) => {
    if (url === "/study/today")
      return { date: "2026-12-10", daily_minutes: 15, courses: [allocation] };
    if (url === "/study/attempts/a") return attempt;
  });
  expect(await screen.findByText("Insufficient time")).toBeVisible();
  expect(screen.getByText(/Time series/)).toBeVisible();
  expect(screen.getByText(/Finish your previous/)).toBeVisible();
  expect(screen.getByText("Budget exceeded")).toBeVisible();
  expect(screen.queryByText(/SECRET/)).toBeNull();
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
it.each(["learn", "error_review", "mixed", "review", "probe", "placement"])(
  "issues the next %s item by mode and passes local day context",
  async (kind) => {
    const mode = kind === "learn" ? "new" : kind === "error_review" ? "review" : kind;
    const { click, fetch } = open(root, (url, method, body) => {
      if (url === "/study/today")
        return {
          daily_minutes: 20,
          courses: [
            {
              ...allocation,
              entries: [
                {
                  ...entry,
                  kind,
                  mode,
                  label: "Start set",
                  item_ids: ["j", "i"],
                  item_id: "i",
                  attempt_ids: [],
                  variant: "without_choices",
                },
              ],
            },
          ],
        };
      if (method === "POST") {
        expect(body).toEqual({ mode, item_id: "i", entry_id: "1" });
        return attempt;
      }
      return attempt;
    });
    await click(/Start set/);
    expect(await screen.findByText("Choose the slope")).toBeVisible();
    const params = new URL(
      fetch.mock.calls.find(([p]) => p.includes("/study/today"))![0],
      location.href,
    ).searchParams;
    expect(params.get("timezone")).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone);
    expect(params.get("locale")).toBe("en");
  },
);
it("requires confirmation to expose a sealed exam", async () => {
  const confirm = vi.fn().mockReturnValueOnce(false).mockReturnValueOnce(true);
  vi.stubGlobal("confirm", confirm);
  const { user, fetch } = open(root + "/materials", (url, method) => {
    if (url === "/materials") return { files: [], supported_uploads: [] };
    if (method === "PATCH") return null;
    return {
      state: "idle",
      counts: {},
      steps: [],
      warnings: [],
      files: [{ path: "exam.pdf", sealed: true, role: "past_exam", status: "ready" }],
    };
  });
  const box = await screen.findByRole("checkbox", { name: "Sealed" });
  await user.click(box);
  expect(fetch.mock.calls.some(([, i]) => i?.method === "PATCH")).toBe(false);
  await user.click(box);
  expect(fetch.mock.calls.some(([, i]) => i?.method === "PATCH")).toBe(true);
});
it("opens only the assigned worked example before issuing the target", async () => {
  const { click, fetch } = open(root, (url, method) => {
    if (url === "/study/today")
      return {
        courses: [
          {
            ...allocation,
            entries: [
              {
                ...entry,
                label: "Learn slopes",
                kind: "learn",
                mode: "new",
                item_id: "i",
                worked_example_item_id: "ex",
              },
            ],
          },
        ],
      };
    if (url === "/study/worked-examples/ex")
      return { item: attempt.item, worked_solution_markdown: "See the negative slope" };
    if (method === "POST" || url.endsWith("/a")) return attempt;
  });
  await click(/Learn slopes/);
  expect(await screen.findByText("See the negative slope")).toBeVisible();
  expect(fetch.mock.calls.some(([, i]) => i?.method === "POST")).toBe(false);
  await click("Try the next problem");
  expect(await screen.findByText("Commit answer")).toBeVisible();
});
it("saves the global daily budget with the browser time zone", async () => {
  const { user, click, fetch } = open("/", (url, method) => {
    if (method === "PUT") return { daily_minutes: 50, timezone: "UTC" };
    return { daily_minutes: 15, courses: [allocation] };
  });
  await user.click(await screen.findByText("Daily budget"));
  const field = screen.getByLabelText("Daily minutes");
  await user.clear(field);
  await user.type(field, "50");
  await click("Save budget");
  const request = fetch.mock.calls.find(
    ([p, i]) => p.endsWith("/study/settings") && i?.method === "PUT",
  );
  expect(JSON.parse(String(request?.[1]?.body))).toEqual({
    daily_minutes: 50,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
  });
});
it("uses the course override for an existing allocation", async () => {
  const { user, click, fetch } = open(root, (url, method) =>
    method === "POST" ? null : { daily_minutes: 60, courses: [allocation] },
  );
  await user.click(await screen.findByText("Adjust minutes"));
  const field = screen.getByLabelText("Minutes");
  await user.clear(field);
  await user.type(field, "35");
  await click("Apply");
  const request = fetch.mock.calls.find(([p]) => p.endsWith("/study/overrides"));
  expect(JSON.parse(String(request?.[1]?.body))).toEqual({ kind: "set_course_minutes", value: 35 });
});
it.each([
  ["lesson", "/lessons/c"],
  ["mock", "/exam"],
  ["sealed_mock", "/exam"],
  ["error_review", "/attempts/a"],
])("navigates %s without issuing a new attempt", async (kind, destination) => {
  const { click, fetch } = open(root, (url) => {
    if (url === "/study/today")
      return {
        courses: [
          { ...allocation, entries: [{ ...entry, label: "Open planned entry", kind, mode: null }] },
        ],
      };
    if (url === "/lessons/c") return { markdown: "## Concept", sources: [] };
    if (url === "/study/attempts/a") return attempt;
  });
  await click(/Open planned entry/);
  expect(window.location.pathname).toBe(root + destination);
  expect(fetch.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
});
