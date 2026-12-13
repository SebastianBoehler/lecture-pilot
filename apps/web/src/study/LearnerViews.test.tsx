import { expect, it } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { allocation, concept, entry, open, progress, root } from "./testStudy";

const areas = [
  { id: "a", title: "Calculus", exam_weight: 0.75, order: 0, concept_count: 1 },
  { id: "b", title: "Geometry", exam_weight: 0.25, order: 1, concept_count: 1 },
];
const concepts = [
  { ...concept, area_id: "a" },
  { ...concept, id: "d", title: "Shapes", area_id: "b", evidence_state: "needs_work" },
];
const teaching = {
  ...entry,
  hide_method_title: false,
  kind: "learn",
  text: { code: "learn", params: { title: "Slopes" } },
};
function today(first: object, failure = false) {
  return open(root, (url) => {
    if (url === "/study/today")
      return { courses: [{ ...allocation, entries: [first], spent_today_minutes: 3 }] };
    if (url === "/knowledge/areas") return { areas };
    if (url === "/knowledge/concepts") return { concepts, edges: [] };
    if (url === "/posters/c")
      return failure
        ? Response.json({ detail: { code: "poster_failed" } }, { status: 502 })
        : {
            concept_id: "c",
            caption: "Slope diagram",
            visual: {
              type: "steps",
              points: [
                { x: 0, y: 0 },
                { x: 1, y: 1 },
              ],
              x_label: "x",
              y_label: "y",
            },
          };
  });
}

it.each(["learn", "lesson"])("draws the poster only when teaching (%s)", async (kind) => {
  today({ ...teaching, kind });
  expect(await screen.findByRole("img", { name: "Slope diagram" })).toBeVisible();
  expect(screen.getByText("3 of 15 min studied")).toBeVisible();
});
it.each([
  "probe",
  "placement",
  "review",
  "reentry",
  "mixed",
  "error_review",
  "mock",
  "sealed_mock",
  "resume",
])("never requests a poster for %s", async (kind) => {
  const { fetch, container } = today({
    ...teaching,
    kind,
    text: { code: kind, params: { title: "Slopes", n: 1 } },
  });
  await waitFor(() =>
    expect(container.querySelector(".plan-hero")).toHaveAttribute("data-area", "0"),
  );
  expect(fetch.mock.calls.some(([url]) => url.includes("/posters/"))).toBe(false);
  expect(screen.queryByRole("img")).toBeNull();
});
it("keeps hidden entries neutral even with a stray title", async () => {
  const { fetch, container } = today({ ...teaching, hide_method_title: true });
  await screen.findByText("Start practice");
  expect(screen.queryByText(/Slopes|Calculus/)).toBeNull();
  expect(container.querySelector(".plan-hero")).not.toHaveAttribute("data-area");
  expect(fetch.mock.calls.some(([url]) => /posters|areas|concepts/.test(url))).toBe(false);
});
it("keeps a failed poster typographic", async () => {
  const { fetch } = today(teaching, true);
  await waitFor(() =>
    expect(fetch.mock.calls.some(([url]) => url.endsWith("/posters/c"))).toBe(true),
  );
  expect(await screen.findByRole("heading", { name: /Slopes/ })).toBeVisible();
  expect(screen.queryByRole("img")).toBeNull();
});
it("refreshes area assignments after generation and intersects search, state and area", async () => {
  let reads = 0;
  let ready = false;
  const { user, click } = open(root + "/map", (url) => {
    if (url === "/knowledge/areas") {
      if (!reads++) return Response.json({ status: "generating" }, { status: 202 });
      ready = true;
      return { areas };
    }
    if (url === "/knowledge/concepts")
      return {
        concepts: ready ? concepts : concepts.map((x) => ({ ...x, area_id: null })),
        edges: [],
      };
    return { items: [] };
  });
  const box = await screen.findByRole("searchbox");
  expect(screen.queryByRole("button", { name: /Geometry/ })).toBeNull();
  await screen.findByRole("button", { name: /Geometry.*25%/ }, { timeout: 3000 });
  await click(/Geometry.*25%/);
  expect(await screen.findByRole("button", { name: /Shapes.*Needs work/ })).toBeVisible();
  expect(screen.queryByRole("button", { name: /Slopes/ })).toBeNull();
  await user.selectOptions(screen.getByLabelText("Mastery"), "untested");
  expect(screen.getByText("No matching topics.")).toBeVisible();
  await user.type(box, "slop");
  await user.selectOptions(screen.getByLabelText("Area"), "");
  expect(screen.getByRole("button", { name: /Slopes.*Untested/ })).toBeVisible();
});
it.each([404, 409, 502, 200])("keeps the list usable without areas (%s)", async (status) => {
  open(root + "/map", (url) =>
    url === "/knowledge/areas"
      ? Response.json({ areas: [] }, { status })
      : url === "/knowledge/concepts"
        ? { concepts, edges: [] }
        : { items: [] },
  );
  expect(await screen.findByRole("button", { name: /Shapes.*Needs work/ })).toBeVisible();
  expect(screen.queryByLabelText("Area")).toBeNull();
});
it("shows affected topics only on the proposal page and applies the supplied body", async () => {
  const body = { kind: "deprioritise", concept_ids: ["c"] };
  const writes: unknown[] = [];
  const { click, user } = open(root, (url, method, payload) => {
    if (method === "POST") {
      writes.push(payload);
      return null;
    }
    if (url === "/knowledge/concepts") return { concepts, edges: [] };
    return {
      courses: [
        {
          ...allocation,
          entries: [entry],
          deadline_risk: writes.length
            ? null
            : {
                capacity_minutes: 50,
                needed_minutes: 70,
                unavoidable: true,
                proposal: {
                  ...body,
                  accept: { path: root + "/study/overrides", method: "POST", body },
                },
              },
        },
      ],
    };
  });
  const link = await screen.findByRole("link", { name: "View proposal" });
  expect(screen.queryByText(/Slopes|Set aside/)).toBeNull();
  await user.click(link);
  expect(location.pathname).toBe(root + "/proposal");
  expect(await screen.findByText(/^Slopes · \d/)).toBeVisible();
  expect(screen.getByText(/leave out of new practice \(1\)/)).toBeVisible();
  expect(screen.queryByText(/Shapes/)).toBeNull();
  await click("Apply proposal");
  await waitFor(() => expect(location.pathname).toBe(root));
  expect(writes).toEqual([body]);
});
it("counts distinct new topics, demonstrated topics and due reviews, excluding early reviews", async () => {
  const day = {
    ...allocation,
    exam_date: "2027-01-03",
    entries: [
      teaching,
      teaching,
      { ...entry, kind: "review" },
      { ...entry, kind: "review", pulled_forward: true },
    ],
  };
  const { container, click } = open(root + "/progress", (url) =>
    url === "/study/today"
      ? { date: "2026-12-25", courses: [day] }
      : {
          ...progress,
          concepts: [{ ...concept, evidence_state: "demonstrated_after_delay", delayed_passes: 2 }],
        },
  );
  await screen.findByText("Reviews due today");
  expect(container.querySelectorAll(".exam-path time")).toHaveLength(10);
  expect([...container.querySelectorAll(".path-counts dd")].map((x) => x.textContent)).toEqual([
    "1",
    "1",
    "1",
  ]);
  await click("Prepare mock exam");
  expect(location.pathname).toBe(root + "/exam");
});

it("groups full weeks before the final days and includes both dates at fourteen days", async () => {
  const { calendar } = await import("./ExamPath");
  expect(calendar("2027-01-01", "2027-01-15")).toHaveLength(15);
  const path = calendar("2027-01-01", "2027-01-25");
  expect(path.slice(0, 3)).toEqual([
    { date: "2027-01-01", weekEnd: "2027-01-07" },
    { date: "2027-01-08", weekEnd: "2027-01-14" },
    { date: "2027-01-15", weekEnd: null },
  ]);
  expect(path.at(-1)?.date).toBe("2027-01-25");
  expect(calendar("2027-01-26", "2027-01-25")).toEqual([]);
});

it("polls a generating poster and keeps the entry usable during generation", async () => {
  let reads = 0;
  open(root, (url) => {
    if (url === "/study/today") return { courses: [{ ...allocation, entries: [teaching] }] };
    if (url === "/knowledge/areas") return { areas: [] };
    if (url === "/posters/c")
      return reads++
        ? {
            concept_id: "c",
            caption: "Two bars",
            visual: {
              type: "bars",
              bars: [
                { label: "A", value: 1 },
                { label: "B", value: 2 },
              ],
              cumulative: false,
            },
          }
        : Response.json({ status: "generating" }, { status: 202 });
  });
  expect(await screen.findByRole("button", { name: "Start practice" })).toBeEnabled();
  expect(await screen.findByRole("img", { name: "Two bars" }, { timeout: 3000 })).toBeVisible();
  expect(reads).toBe(2);
});

it("renames an area and moves a topic through explicit editing", async () => {
  let group = areas[0],
    row = concepts[0];
  const patches: unknown[] = [];
  const { user, click } = open(root + "/map", (url, method, body) => {
    if (method === "PATCH") {
      patches.push([url, body]);
      if (url === "/knowledge/areas/a") return (group = { ...group, title: "Analysis" });
      if (url === "/knowledge/concepts/c") return (row = { ...row, area_id: "b" });
    }
    if (url === "/knowledge/areas") return { areas: [group, areas[1]] };
    if (url === "/knowledge/concepts") return { concepts: [row, concepts[1]], edges: [] };
    return { items: [] };
  });
  await click(/Calculus.*75%/);
  expect(screen.queryByLabelText("Area name")).toBeNull();
  await click("Edit topic");
  const field = screen.getByLabelText("Area name");
  await user.clear(field);
  await user.type(field, "Analysis");
  await click("Rename area");
  await screen.findByRole("button", { name: /Analysis.*75%/ });
  await user.selectOptions(screen.getByLabelText("Move to area"), "b");
  await screen.findByRole("button", { name: "Edit topic" });
  expect(patches).toEqual([
    ["/knowledge/areas/a", { title: "Analysis" }],
    ["/knowledge/concepts/c", { area_id: "b" }],
  ]);
  expect(screen.getByLabelText("Area")).toHaveValue("");
});

it("refuses a deadline proposal targeting another course", async () => {
  const { click, fetch } = open(root + "/proposal", () => ({
    courses: [
      {
        ...allocation,
        deadline_risk: {
          capacity_minutes: 90,
          needed_minutes: 110,
          proposal: {
            kind: "add_minutes",
            minutes_per_day: 10,
            concept_ids: [],
            accept: { path: "/courses/other/study/overrides", method: "POST", body: { value: 40 } },
          },
        },
      },
    ],
  }));
  await click("Add 10 min per day");
  expect(await screen.findByText(/The plan changed/)).toBeVisible();
  expect(fetch.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
});

it("keeps a hidden check's method out of the queue and plan notes", async () => {
  open(root, () => ({
    courses: [
      {
        ...allocation,
        entries: [entry, { ...teaching, entry_id: "2" }],
        messages: [{ code: "probe_unavailable", params: { title: "Slopes" } }],
      },
    ],
  }));
  await screen.findByText("After that");
  expect(screen.queryByText(/Slopes/)).toBeNull();
});
