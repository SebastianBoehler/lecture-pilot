import { describe, expect, it } from "vitest";

import { materialFilesFromDrop } from "./materialDrop";
import { formatBytes, materialPath, preflightMaterialFiles, uploadBatches } from "./materialUpload";

describe("course material uploads", () => {
  it("keeps relative paths from dropped folders", async () => {
    const file = new File(["content"], "Lecture01-eng.tex");
    const transfer = {
      files: [],
      items: [
        {
          webkitGetAsEntry: () =>
            directoryEntry("course-folder", [fileEntry("Lecture01-eng.tex", file)]),
        },
      ],
    } as unknown as DataTransfer;

    const [dropped] = await materialFilesFromDrop(transfer);

    expect(materialPath(dropped)).toBe("course-folder/Lecture01-eng.tex");
  });

  it("keeps nested folder-picker paths", () => {
    const file = new File(["content"], "Lecture02-eng.tex");
    Object.defineProperty(file, "webkitRelativePath", {
      value: "slides/week-02/Lecture02-eng.tex",
    });

    expect(materialPath(file)).toBe("slides/week-02/Lecture02-eng.tex");
  });

  it("mirrors the advertised server policy before transferring files", () => {
    const hidden = new File(["private"], "notes.md");
    Object.defineProperty(hidden, "webkitRelativePath", { value: ".private/notes.md" });
    const result = preflightMaterialFiles(
      [
        new File(["# Lecture"], "lecture.md"),
        new File(["# Again"], "lecture.md"),
        new File(["build"], "lecture.aux"),
        new File([], "empty.md"),
        new File(["large"], "large.pdf"),
        hidden,
      ],
      [
        { suffix: ".md", kind: "markdown", max_bytes: 1024 },
        { suffix: ".pdf", kind: "pdf", max_bytes: 2 },
      ],
    );

    expect(result.accepted.map((upload) => upload.path)).toEqual(["lecture.md"]);
    expect(result.excluded).toEqual([
      { path: "lecture.md", size: 7, reason: "duplicate", maxBytes: undefined },
      { path: "lecture.aux", size: 5, reason: "unsupported", maxBytes: undefined },
      { path: "empty.md", size: 0, reason: "empty", maxBytes: undefined },
      { path: "large.pdf", size: 5, reason: "oversized", maxBytes: 2 },
      { path: ".private/notes.md", size: 7, reason: "unsafe_path", maxBytes: undefined },
    ]);
  });

  it("leaves type checks to the server until supported uploads are known", () => {
    const result = preflightMaterialFiles([new File(["x"], "slides.key")], []);
    expect(result.accepted.map((upload) => upload.path)).toEqual(["slides.key"]);
  });

  it("splits large selections into bounded requests", () => {
    const uploads = ["a", "b", "c", "d"].map((name) => ({
      file: new File(["1234"], name),
      path: name,
    }));
    const batches = uploadBatches(uploads, { maxFiles: 3, maxBytes: 8 });
    expect(batches.map((batch) => batch.map((upload) => upload.path))).toEqual([
      ["a", "b"],
      ["c", "d"],
    ]);
    expect(uploadBatches(uploads, { maxFiles: 3, maxBytes: 100 }).map((b) => b.length)).toEqual([
      3, 1,
    ]);
  });

  it("formats file sizes compactly", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(2048)).toBe("2.0 KB");
    expect(formatBytes(3 * 1024 * 1024)).toBe("3.0 MB");
  });
});

function fileEntry(name: string, file: File) {
  return {
    isDirectory: false,
    isFile: true,
    name,
    file: (success: (file: File) => void) => success(file),
  };
}

function directoryEntry(name: string, entries: unknown[]) {
  let read = false;
  return {
    isDirectory: true,
    isFile: false,
    name,
    createReader: () => ({
      readEntries: (success: (entries: unknown[]) => void) => {
        success(read ? [] : entries);
        read = true;
      },
    }),
  };
}
