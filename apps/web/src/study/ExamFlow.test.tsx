import { expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { mock, open, root, item, attempt, reveal, grade, concept, cid } from "./testStudy";

it.each([
  { timed: true, kind: "mock" },
  { timed: false, kind: "sealed" },
])("gates lessons and help during $kind and resumes from exam tab", async (flags) => {
  const m = { ...mock, gating: true, ...flags, ends_at: flags.timed ? mock.ends_at : null };
  const lesson = open(root + "/lessons/c", () => ({ markdown: "Private lesson", sources: [] }), [
    m,
  ]);
  expect(await screen.findByText(/Tutor and lessons are paused/)).toBeVisible();
  expect(lesson.fetch.mock.calls.some(([s]) => s.includes("/lessons/"))).toBe(false);
  lesson.unmount();
  const card = open(root + "/attempts/a", () => attempt, [m]);
  await screen.findByText("Commit answer");
  expect(screen.queryByText(/Tutor and lessons are paused/)).toBeNull();
  expect(screen.getByText("Tutor")).not.toBeVisible();
  expect(screen.queryByText("Get a hint")).toBeNull();
  card.unmount();
  const { click } = open(root + "/exam", (url) => (url === "/study/today" ? { courses: [] } : m), [
    m,
  ]);
  await click(/Resume exam/);
  expect(await screen.findByRole("group", { name: item.stem })).toBeVisible();
  if (flags.timed) expect(screen.getByRole("timer")).toHaveTextContent("10:00");
  else expect(screen.queryByRole("timer")).toBeNull();
});
it("sends retained image refs even when editing after a new upload", async () => {
  const puts: FormData[] = [];
  const { user, fetch } = open(root + "/mocks/m", (url, method, data) => {
    if (method === "PUT") {
      puts.push(data as FormData);
      return { images: ["/old", "/new"] };
    }
    return {
      ...mock,
      items: [{ ...item, form: "explain" }],
      answers: { i: { images: ["/old"], markdown: "a" } },
    };
  });
  vi.stubGlobal(
    "URL",
    class extends URL {
      static createObjectURL() {
        return "blob:test";
      }
      static revokeObjectURL() {}
    },
  );
  await user.upload(
    await screen.findByLabelText("Photo"),
    new File(["x"], "x.jpg", { type: "image/jpeg" }),
  );
  await waitFor(() => expect(puts.length).toBe(1));
  await user.type(screen.getByLabelText("Your answer"), "b");
  await waitFor(() => expect(puts.length).toBe(2));
  expect(puts[0].get("keep_images")).toBe('["/old"]');
  expect(puts[1].get("keep_images")).toBe('["/old","/new"]');
  expect(puts[1].has("images[]")).toBe(false);
  expect(fetch.mock.calls.some(([u]) => u.endsWith("/old"))).toBe(false);
});
it.each(["worksheet", "mock"])(
  "prints a %s separately from solutions, finishes, self-grades and compares photos",
  async (kind) => {
    const worksheet = kind === "worksheet";
    const base = worksheet ? "/study/worksheets/w" : "/study/mocks/m";
    const paper = {
      ...mock,
      attempts: { i: "a" },
      delivery: "paper",
      timed: false,
      ends_at: null,
      worksheet_id: "w",
      course_id: cid,
    };
    vi.stubGlobal(
      "URL",
      class extends URL {
        static createObjectURL() {
          return "blob:test";
        }
        static revokeObjectURL() {}
      },
    );
    const confirm = vi.fn().mockReturnValue(true);
    vi.stubGlobal("confirm", confirm);
    let finished = false,
      marked = false,
      photo = false;
    const { click, user } = open(worksheet ? root : root + "/exam", (url, method, body) => {
      if (url === "/study/today")
        return {
          courses: [
            {
              course_id: cid,
              next_action: { kind: "entry", entry_id: "1" },
              ready: true,
              entries: [
                {
                  entry_id: "1",
                  text: { code: "mixed", params: { n: 1 } },
                  kind: "mixed",
                  mode: "mixed",
                  item_ids: ["i"],
                },
              ],
              messages: [],
              pending: [],
              displaced: [],
              uncovered: [],
            },
          ],
        };
      if (url === "/study/today/worksheet") {
        expect(body).toEqual({
          course_id: cid,
          delivery: "paper",
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        });
        return { worksheet_id: "w" };
      }
      if (url === "/study/mocks") {
        expect(body).toEqual({
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
          delivery: "paper",
          kind: "mock",
          timed: false,
        });
        return paper;
      }
      if (url === "/knowledge/concepts") return { concepts: [concept], edges: [] };
      if (url.endsWith("/pdf"))
        return new Response("pdf", { headers: { "Content-Type": "application/pdf" } });
      if (url === base + "/finish") {
        expect(body).toEqual({ confidence: { i: 3 } });
        finished = true;
      }
      if (url === base + "/items/i/self-grade") {
        expect(body).toMatchObject({ criteria_met: ["s"] });
        marked = true;
      }
      if (url === base + "/items/i/photo") {
        expect((body as FormData).getAll("images[]").map((f) => (f as File).name)).toEqual([
          "x.jpg",
          "z.jpg",
        ]);
        photo = true;
      }
      return {
        ...paper,
        summary: { agreement: photo ? [{ item_id: "i", agree: true }] : [] },
        finished_at: finished ? "2030-01-01" : null,
        results: finished
          ? [
              {
                ...attempt,
                reveal,
                paper: true,
                self_mark: marked ? "saved" : "pending",
                criteria_met: marked ? ["s"] : null,
                grade: photo
                  ? {
                      ...grade,
                      score: 1,
                      verdicts: [{ criterion_id: "s", met: true, outcome: "met" }],
                    }
                  : null,
              },
            ]
          : [],
      };
    });
    if (worksheet) await click("Print today's set");
    else {
      await user.click(await screen.findByLabelText("Paper"));
      await user.click(screen.getByLabelText("Timed"));
      await click("Prepare printable exam");
    }
    expect(await screen.findByText(worksheet ? "Print worksheet" : "Print exam")).toBeVisible();
    expect(screen.queryByText("Secret solution")).toBeNull();
    const pdf = screen.getByRole("link", { name: worksheet ? "Print worksheet" : "Print exam" });
    expect(pdf).toHaveAttribute("href", "/api" + (worksheet ? "" : root) + base + "/pdf");
    expect(pdf).toHaveAttribute("target", "_blank");
    expect(pdf).toHaveAttribute("rel", "noopener");
    expect(screen.getByText("Open printable page")).toHaveAttribute(
      "href",
      "/api" + (worksheet ? "" : root) + base + "/pdf?format=html",
    );
    expect(screen.queryByText("Print solutions")).toBeNull();

    await user.click(screen.getByText(/Rate confidence/));
    expect(screen.queryByText("Secret solution")).toBeNull();
    await user.selectOptions(await screen.findByLabelText(/Confidence · 1/), "3");
    await click("I finished");
    expect(await screen.findByText("Secret solution")).toBeVisible();
    expect(screen.getByText("Print solutions")).toHaveAttribute(
      "href",
      "/api" + (worksheet ? "" : root) + base + "/solutions/pdf",
    );
    expect(screen.queryByLabelText(/Second opinion/)).toBeNull();
    expect(screen.queryByText("Skip self-mark")).toBeNull();
    await user.click(screen.getByLabelText(/Correct sign/));
    await click("Save self-grade");
    await user.upload(
      await screen.findByLabelText(/Second opinion/),
      ["x", "y", "z"].map((name) => new File(["x"], name + ".jpg", { type: "image/jpeg" })),
    );
    await click(/Remove · y.jpg/);
    await click("Request second opinion");
    expect(await screen.findByText(/Grades agree/)).toBeVisible();
    expect(photo).toBe(true);
    if (worksheet) {
      await click("Return to plan");
      expect(location.pathname).toBe(root);
    }
  },
);
it("shows disagreement for a finished paper and links to adjudication", async () => {
  const { click } = open(root + "/mocks/m", (url) => {
    if (url.endsWith("/attempts/a"))
      return {
        ...attempt,
        reveal,
        grade: { ...grade, disputed: true },
        stage: "done",
        self_mark: "saved",
      };
    return {
      ...mock,
      delivery: "paper",
      finished_at: "2030-01-02",
      summary: { agreement: [{ item_id: "i", agree: false }] },
      results: [
        {
          ...attempt,
          course_id: cid,
          reveal,
          self_mark: "saved",
          criteria_met: ["s"],
          grade: { ...grade, disputed: true },
        },
      ],
    };
  });
  expect(await screen.findByText(/Grades disagree/)).toBeVisible();
  await click("Review disagreement");
  expect(await screen.findByText("Uphold grade")).toBeVisible();
});
it("requires a deliberate mock order before autosaving, then retains opaque IDs", async () => {
  let saved: FormData | undefined;
  const { click } = open(root + "/mocks/m", (url, method, data) => {
    if (method === "PUT") {
      saved = data as FormData;
      return { images: [] };
    }
    return { ...mock, items: [{ ...item, form: "ordering", ordering_steps: item.choices }] };
  });
  await screen.findByText("Keep this order");
  expect(saved).toBeUndefined();
  await click("Keep this order");
  await waitFor(() => expect(saved?.get("ordering")).toBe('["a","b"]'));
});
it("withholds exam totals and named errors until self-mark and returns from review", async () => {
  const { click } = open(root + "/mocks/m", (url) => {
    const a = { ...attempt, grade, mock_id: "m", stage: "revealed", reveal };
    if (url.endsWith("/attempts/a"))
      return {
        ...a,
        stage: "done",
        self_mark: "saved",
        correction_allowed: false,
        grade: { ...grade, score: 1, named_error: null },
      };
    return {
      ...mock,
      submitted_at: mock.now,
      results: [a],
      summary: {
        score: 1,
        max_score: 2,
        verified_score: 0,
        by_concept: [{ title: "Slopes", named_errors: ["Sign inversion"] }],
      },
    };
  });
  await screen.findByText(/Review each answer/);
  expect(screen.queryByText(/Total ·/)).toBeNull();
  expect(screen.queryByText(/Sign inversion/)).toBeNull();
  await click("Review answer");
  await click("Return to exam");
  expect(await screen.findByText("Exam results")).toBeVisible();
});
it("keeps lessons available for an untimed unsealed mock", async () => {
  open(root + "/lessons/c", () => ({ markdown: "## Available lesson", sources: [] }), [
    { ...mock, gating: false, timed: false, ends_at: null },
  ]);
  expect(await screen.findByText("Available lesson")).toBeVisible();
});
