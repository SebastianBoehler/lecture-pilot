import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import type { CourseMaterialFile } from "./shared/courseApi";
import { mockLocalApi } from "./shared/testFixtures";
import type { Course } from "./shared/types";

afterEach(() => {
  vi.unstubAllGlobals();
  window.history.pushState({}, "", "/");
});

const created: Course = {
  id: "stats",
  title: "Statistics II",
  language: "de",
  exam_date: "2027-02-15",
  daily_minutes: 45,
  exam_notes: "Closed book",
  material_count: 0,
};

const supported_uploads = [
  { suffix: ".pdf", kind: "pdf", max_bytes: 1024 },
  { suffix: ".tex", kind: "latex", max_bytes: 1024 },
];

function courseApi() {
  const base = mockLocalApi();
  let courses: Course[] = [];
  let files: CourseMaterialFile[] = [];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const method = init?.method ?? "GET";
    if (url.endsWith("/courses") && method === "POST") {
      courses = [created];
      return json(created);
    }
    if (url.endsWith("/courses")) return json(courses);
    if (url.endsWith("/knowledge/status"))
      return json({ state: "idle", files: [], steps: [], counts: {}, warnings: [] });
    if (url.endsWith("/courses/stats/materials") && method === "POST") {
      const parts = (init?.body as FormData).getAll("files") as File[];
      if (parts[0]?.name === "prior.pdf")
        return json({
          files: [{ path: "prior.pdf", size_bytes: 100, kind: "pdf", status: "ready" }],
          supported_uploads,
          results: [{ path: "prior.pdf", status: "rejected", error: "Replacement failed" }],
        });
      files = parts
        .filter((part) => !part.name.endsWith("broken.pdf"))
        .map((part) => ({
          path: part.name,
          kind: "pdf",
          size_bytes: part.size,
          status: "indexed",
        }));
      return json({
        supported_uploads,
        files,
        results: parts.map((part) =>
          part.name.endsWith("broken.pdf")
            ? { path: part.name, status: "rejected", error: "The PDF could not be read." }
            : { path: part.name, status: "uploaded", unchanged: false },
        ),
      });
    }
    if (url.endsWith("/courses/stats/materials")) return json({ files, supported_uploads });
    if (url.includes("/courses/stats/materials/") && method === "DELETE") {
      const path = decodeURIComponent(url.split("/materials/")[1]);
      files = files.filter((file) => file.path !== path);
      return json(null);
    }
    return base(url, init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("local course setup", () => {
  it("keeps a previously stored file visible when its replacement is rejected", async () => {
    window.history.pushState({}, "", "/courses/stats/materials");
    const api = courseApi();
    await api("/courses", { method: "POST" });
    render(<App />);
    await screen.findByText("Accepted: .pdf, .tex");
    await userEvent.upload(
      screen.getByTestId("material-folder-input"),
      folderFile("prior.pdf", "new"),
    );
    expect(await screen.findByText("Replacement failed")).toBeVisible();
    expect(screen.getByText("Ready")).toBeVisible();
  });
  it("creates a course and opens its materials page", async () => {
    const fetchMock = courseApi();
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText(/no courses yet/i)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "New course" }));
    await user.type(screen.getByLabelText("Course title"), "Statistics II");
    await user.selectOptions(screen.getByLabelText("Course language"), "de");
    await user.type(screen.getByLabelText("Exam date (optional)"), "2027-02-15");
    await user.click(screen.getByText("Exam details (optional)"));
    await user.type(screen.getByLabelText("Daily study minutes (optional)"), "45");
    await user.type(screen.getByLabelText("Exam notes (optional)"), "Closed book");
    await user.click(screen.getByRole("button", { name: "Create course" }));

    expect(await screen.findByRole("heading", { name: "Materials" })).toBeVisible();
    expect(window.location.pathname).toBe("/courses/stats/materials");
    const [, init] = fetchMock.mock.calls.find(
      ([url, request]) => url.endsWith("/courses") && request?.method === "POST",
    )!;
    expect(JSON.parse(String(init?.body))).toEqual({
      title: "Statistics II",
      language: "de",
      exam_date: "2027-02-15",
      daily_minutes: 45,
      exam_notes: "Closed book",
    });
    expect(new Headers(init?.headers).has("X-User-Id")).toBe(false);
  });

  it("uploads a folder with relative paths and shows local and server rejections", async () => {
    window.history.pushState({}, "", "/courses/stats/materials");
    const fetchMock = courseApi();
    await fetchMock("/courses", { method: "POST" });
    const user = userEvent.setup({ applyAccept: false });
    render(<App />);

    await user.click(await screen.findByText("Supported formats"));
    expect(screen.getByText("Accepted: .pdf, .tex")).toBeVisible();
    await user.upload(screen.getByTestId("material-folder-input"), [
      folderFile("week-01/slides.pdf", "%PDF-1"),
      folderFile("week-01/broken.pdf", "%PDF-2"),
      folderFile("week-01/build.aux", "aux"),
    ]);

    const results = await screen.findByRole("region", { name: "Upload results" });
    await waitFor(() => expect(within(results).getAllByText("Uploaded")).toHaveLength(1));
    expect(within(results).getByText("File type not supported")).toBeVisible();
    expect(within(results).getByText("The PDF could not be read.")).toBeVisible();
    const upload = fetchMock.mock.calls.find(
      ([url, request]) => url.endsWith("/materials") && request?.method === "POST",
    )!;
    const sent = (upload[1]?.body as FormData).getAll("files") as File[];
    expect(sent.map((file) => file.name)).toEqual(["week-01/slides.pdf", "week-01/broken.pdf"]);

    const stored = screen.getByRole("region", { name: /Files in this course/ });
    expect(within(stored).getByText("week-01/slides.pdf")).toBeVisible();
    expect(within(stored).getByText("Indexed")).toBeVisible();

    vi.stubGlobal(
      "confirm",
      vi.fn(() => true),
    );
    await user.click(within(stored).getByText("week-01/slides.pdf"));
    await user.click(within(stored).getByRole("button", { name: "Delete week-01/slides.pdf" }));
    expect(await within(stored).findByText("No files yet.")).toBeVisible();
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/courses/stats/materials/week-01/slides.pdf"),
      expect.objectContaining({ method: "DELETE" }),
    );
  });
});

function folderFile(path: string, content: string) {
  const file = new File([content], path.split("/").at(-1)!);
  Object.defineProperty(file, "webkitRelativePath", { value: path });
  return file;
}

function json(payload: unknown) {
  return { ok: true, status: 200, json: async () => payload };
}
it("isolates corrupt course records from usable courses", async () => {
  const base = mockLocalApi();
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) =>
    url.endsWith("/courses")
      ? Promise.resolve(json([created, { id: "broken", error: "Corrupt course file" }]))
      : base(url, init),
  );
  render(<App />);
  expect(await screen.findByText(/Corrupt course file/)).toHaveTextContent("broken");
  expect(screen.getByText("Statistics II")).toBeVisible();
});
it("distinguishes unchanged uploads and ignored files from new files", async () => {
  const base = mockLocalApi();
  vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
    if (url.endsWith("/courses")) return json([created]);
    if (url.endsWith("/knowledge/status"))
      return json({ state: "idle", files: [], steps: [], counts: {}, warnings: [] });
    if (url.endsWith("/materials"))
      return json({
        files: [],
        supported_uploads,
        results: [
          { path: "a.pdf", status: "uploaded", unchanged: true },
          { path: "b.pdf", status: "ignored" },
          { path: "c.pdf", status: "uploaded" },
        ],
      });
    return base(url, init);
  });
  window.history.pushState({}, "", "/courses/stats/materials");
  render(<App />);
  await screen.findByText("Accepted: .pdf, .tex");
  await userEvent.upload(
    screen.getByTestId("material-folder-input"),
    ["a", "b", "c"].map((x) => folderFile(x + ".pdf", "content")),
  );
  await userEvent.click(await screen.findByText(/Show upload details/));
  expect(await screen.findByText("Unchanged")).toBeVisible();
  expect(screen.getByText("Ignored")).toBeVisible();
  expect(screen.getByText("Uploaded")).toBeVisible();
});
