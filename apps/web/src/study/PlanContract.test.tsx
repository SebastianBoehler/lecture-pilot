import { expect, it } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { allocation, attempt, cid, entry, mock, open, reveal, root } from "./testStudy";
import type { Entry, Ingestion } from "./types";

it.each([
  ["rate_confidence", "rate your confidence"],
  ["reveal", "see the solution"],
  ["self_mark", "mark your answer"],
  ["correct", "correct your answer"],
] as const)("resumes %s without reissuing", async (stage, label) => {
  const resume = { ...entry, stage } satisfies Entry;
  const { click, fetch } = open(root, (url) =>
    url === "/study/today"
      ? {
          courses: [
            {
              ...allocation,
              next_action: { kind: "attempt", attempt_id: "a", entry_id: "1" },
              entries: [resume],
            },
          ],
        }
      : attempt,
  );
  await click(new RegExp("Continue: " + label));
  expect(location.pathname).toBe(root + "/attempts/a");
  expect(fetch.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
});

it("renders an unbuilt course with null phase and days in the requested language", async () => {
  localStorage.setItem("lecturepilot.locale", "de");
  const { fetch } = open(root, () => ({
    courses: [
      { ...allocation, ready: false, next_action: { kind: "setup", setup: "build_knowledge" } },
    ],
  }));
  expect(await screen.findByRole("button", { name: "Materialien öffnen" })).toBeVisible();
  expect(fetch.mock.calls.some(([url]) => url.includes("locale="))).toBe(false);
  expect(screen.queryByText(/null|NaN/)).toBeNull();
});

it("shows a missing example without exposing a bare question or blocking practice", async () => {
  const learn = {
    ...entry,
    kind: "learn",
    text: { code: "learn", params: { title: "Slopes" } },
    item_id: "i",
    worked_example_item_id: "ex",
  } satisfies Entry;
  const { click, fetch } = open(root, (url) => {
    if (url === "/study/today") return { courses: [{ ...allocation, entries: [learn] }] };
    if (url.endsWith("/worked-examples/ex"))
      return Response.json({ code: "no_worked_example" }, { status: 404 });
    return attempt;
  });
  await click(/Study example/);
  expect(await screen.findByText("No worked example is available.")).toBeVisible();
  expect(screen.queryByText(attempt.item.stem)).toBeNull();
  const request = fetch.mock.calls.find(([url]) => url.includes("worked-examples"))!;
  expect(new URL(request[0], location.href).searchParams.get("timezone")).toBe(
    Intl.DateTimeFormat().resolvedOptions().timeZone,
  );
  await click("Try the next problem");
  expect(await screen.findByText("Commit answer")).toBeVisible();
});

it("returns to unfinished worksheet reviews even with no plan entries", async () => {
  const { click, fetch } = open(
    root,
    (url) =>
      url === "/study/today" ? { courses: [allocation] } : { ...mock, finished_at: mock.now },
    [],
    [
      { course_id: cid, worksheet_id: "w", finished_at: mock.now, plan_date: "2030-01-01" },
      { course_id: "physics", worksheet_id: "other", finished_at: mock.now },
    ],
  );
  await click(/Finish reviewing/);
  expect(
    fetch.mock.calls.some(([url]) => url.endsWith("/study/worksheets?status=awaiting_review")),
  ).toBe(true);
  expect(location.pathname).toBe("/worksheets/w");
});

it("disables unbuilt and failed roles, shows unknown progress, and retries an interrupted build", async () => {
  const file = {
    path: "notes.pdf",
    kind: "pdf",
    role: null,
    role_source: null,
    sealed: false,
    seal_decision_pending: false,
    page_count: 0,
    pages_extracted: 0,
    status: "pending",
  } as const;
  const data = {
    state: "interrupted",
    steps: [{ name: "Extract", state: "running", done: 1, total: null }],
    counts: { concepts: 0, items_authentic: 0, items_generated: 0, items_hidden: 0 },
    files: [file, { ...file, path: "bad.pdf", status: "failed", role: "notes" }],
    warnings: [],
    cost_usd_estimate: null,
  } satisfies Ingestion;
  let retried = false;
  const { click } = open(root + "/materials", (url, method) => {
    if (url === "/materials")
      return {
        files: data.files.map(({ path }) => ({ path, size_bytes: 101, status: "ready" })),
        supported_uploads: [],
      };
    if (url === "/knowledge/ingest" && method === "POST") retried = true;
    if (method === "POST") return Response.json({ ...data, state: "running" }, { status: 202 });
    return retried ? { ...data, state: "done" } : data;
  });
  await click(/notes.pdf/);
  const role = await screen.findByLabelText(/Role · notes/);
  expect(role).toBeDisabled();
  expect(role).toHaveDisplayValue("Unclassified");
  await click(/bad.pdf/);
  expect(screen.getByLabelText(/Role · bad/)).toBeDisabled();
  expect(screen.queryByRole("progressbar")).toBeNull();
  expect(screen.getByText("Preparation was interrupted")).toBeVisible();
  await click("Retry");
  expect(await screen.findByRole("progressbar")).not.toHaveAttribute("value");
  expect(await screen.findByText("Ready to study")).toBeVisible();
});

it("enforces both mock duration limits on timed course practice", async () => {
  const { user } = open(root + "/exam", () => ({ courses: [] }));
  const minutes = await screen.findByLabelText("Minutes");
  expect(minutes).toHaveAttribute("min", "5");
  expect(minutes).toHaveAttribute("max", "600");
  expect(screen.getByText(/5–600 minutes/)).toBeVisible();
  for (const n of [4, 5, 600, 601, 5.5]) {
    await user.clear(minutes);
    await user.type(minutes, String(n));
    const start = screen.getByRole("button", { name: "Start practice exam" });
    if (n === 5 || n === 600) await waitFor(() => expect(start).toBeEnabled());
    else expect(start).toBeDisabled();
  }
});

it("reopens the remaining paper questions after saving the first mark and leaving", async () => {
  let saved = false;
  const { click, user } = open(
    "/worksheets/w",
    (url, method) => {
      if (url === "/study/today") return { courses: [allocation] };
      if (method === "POST" && url.endsWith("/items/i/self-grade")) saved = true;
      const first = {
        ...attempt,
        paper: true,
        worksheet_id: "w",
        stage: "revealed",
        reveal,
        self_mark: saved ? "saved" : "pending",
        criteria_met: saved ? ["s"] : null,
      };
      const second = {
        ...first,
        attempt_id: "b",
        item: { ...attempt.item, id: "j" },
        self_mark: "pending",
        criteria_met: null,
      };
      return {
        ...mock,
        delivery: "paper",
        timed: false,
        ends_at: null,
        finished_at: mock.now,
        items: [first.item, second.item],
        results: [first, second],
      };
    },
    [],
    [{ course_id: cid, worksheet_id: "w", finished_at: mock.now }],
  );
  await user.click((await screen.findAllByLabelText(/Correct sign/))[0]);
  await user.click(screen.getAllByText("Save self-grade")[0]);
  await screen.findByText("Next unmarked question");
  await click("Return to plan");
  await click(/Finish reviewing/);
  expect(await screen.findByLabelText(/Correct sign/)).toBeEnabled();
  expect(screen.getByText("Save self-grade")).toBeEnabled();
  await click(/Question 1/);
  expect(screen.getByLabelText(/Correct sign/)).toBeChecked();
  expect(screen.getByLabelText(/Correct sign/)).toBeDisabled();
});

it("keeps an empty setup free of preparation actions until files exist", async () => {
  open(root + "/materials", (url) =>
    url === "/materials"
      ? { files: [], supported_uploads: [] }
      : { state: "idle", counts: {}, steps: [], warnings: [], files: [] },
  );
  expect(await screen.findByText("No files yet.")).toBeVisible();
  expect(screen.queryByText("Prepare course")).toBeNull();
});
it("groups storage and preparation by path, searches originals and suppresses raw progress", async () => {
  const files = Array.from({ length: 14 }, (_, i) => ({
    path: "week" + i + ".pdf",
    role: "slides",
    status: "ready",
    page_count: 1,
    pages_extracted: 1,
    size_bytes: 101,
  }));
  const { user } = open(root + "/materials", (url) =>
    url === "/materials"
      ? { files, supported_uploads: [] }
      : {
          state: "done",
          stale: true,
          counts: { concepts: 10, items_authentic: 1, items_generated: 0, items_hidden: 0 },
          steps: [{ name: "gap-critic", state: "done", done: 0, total: 0 }],
          warnings: [],
          files,
        },
  );
  expect(await screen.findByText("Update course")).toBeVisible();
  expect(screen.queryByText("Go to Today")).toBeNull();
  expect(screen.queryByText(/gap-critic|0\/0/)).toBeNull();
  expect(screen.getAllByRole("listitem")).toHaveLength(10);
  expect(screen.queryByLabelText(/Role ·/)).toBeNull();
  await user.type(screen.getByRole("searchbox"), "week8");
  expect(screen.getAllByText("week8.pdf")).toHaveLength(1);
  expect(screen.getAllByRole("listitem")).toHaveLength(1);
});

it("surfaces changed files even when a previous build says done", async () => {
  const path = "changed.pdf";
  const { click } = open(root + "/materials", (url) =>
    url === "/materials"
      ? {
          files: [{ path, status: "failed", size_bytes: 100, error: "Upload again" }],
          supported_uploads: [],
        }
      : {
          state: "done",
          counts: {},
          steps: [],
          warnings: [],
          files: [{ path, status: "ready", role: "slides" }],
        },
  );
  expect(await screen.findByText(/file needs attention/)).toBeVisible();
  expect(screen.queryByText("Go to Today")).toBeNull();
  await click(/changed.pdf/);
  expect(screen.getByText("Upload again")).toBeVisible();
});

it("requires a fresh preparation when the server flags a stale snapshot", async () => {
  const { user } = open(root + "/materials", (url) =>
    url === "/materials"
      ? { files: [{ path: "new.pdf", status: "ready", size_bytes: 101 }], supported_uploads: [] }
      : {
          state: "done",
          stale: true,
          counts: { concepts: 4, items_authentic: 1, items_generated: 0, items_hidden: 0 },
          steps: [],
          warnings: [],
          files: [{ path: "deleted.pdf", role: "slides", status: "ready" }],
        },
  );
  expect(await screen.findByText("Update course")).toBeVisible();
  expect(screen.queryByText("Go to Today")).toBeNull();
  expect(screen.queryByText("deleted.pdf")).toBeNull();
  await user.click(screen.getByText("new.pdf"));
  expect(screen.getByText("Delete file")).toBeVisible();
});

it("numbers opaque filenames within their role before searching and filtering", async () => {
  const files = ["past_exam", "past_exam", "slides", "past_exam", "slides", "past_exam"].map(
    (role, i) => ({ role, path: String(i).repeat(64) + ".pdf", status: "ready", size_bytes: 101 }),
  );
  const { user } = open(root + "/materials", (url) =>
    url === "/materials"
      ? { files, supported_uploads: [] }
      : { state: "idle", counts: {}, steps: [], warnings: [], files },
  );
  await user.selectOptions(await screen.findByLabelText("Filter files"), "past_exam");
  expect(screen.getAllByText(/^Past exam [0-9]+$/).map((x) => x.textContent)).toEqual([
    "Past exam 1",
    "Past exam 2",
    "Past exam 3",
    "Past exam 4",
  ]);
  await user.type(screen.getByRole("searchbox"), "555");
  expect(screen.getByText("Past exam 4")).toBeVisible();
});

it("offers the planned practice when its lesson cannot be written", async () => {
  const learn = {
    ...entry,
    kind: "learn",
    text: { code: "learn_lesson", params: { title: "Slopes" } },
    item_id: "i",
  } satisfies Entry;
  const { click } = open(root, (url, method) => {
    if (url === "/study/today") return { courses: [{ ...allocation, entries: [learn] }] };
    if (url.includes("/lessons/") && method === "GET")
      return Response.json(
        { detail: { code: "lesson_failed", error: "OpenAI API credits are exhausted." } },
        { status: 502 },
      );
    return attempt;
  });
  await click(/Start|Read/);
  expect(await screen.findByText("OpenAI API credits are exhausted.")).toBeVisible();
  await click("Practise without the lesson");
  expect(await screen.findByText("Commit answer")).toBeVisible();
});
