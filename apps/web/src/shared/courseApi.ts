import { apiRequest } from "./apiRequest";
import { jsonPost } from "./api";
import type { Course, CourseLanguage } from "./types";

/** Fields the owner sets when creating or editing a course. */
export type CourseInput = {
  title: string;
  language: CourseLanguage;
  exam_date?: string | null;
  daily_minutes?: number | null;
  exam_notes?: string | null;
};

type MaterialStatus = "indexed" | "rejected" | "uploaded" | "processing" | "ready" | "failed";

export type CourseMaterialFile = {
  path: string;
  kind: string;
  size_bytes: number;
  status: MaterialStatus;
  error?: string | null;
};

export type SupportedUpload = {
  suffix: string;
  kind: string;
  max_bytes: number;
};

export type CourseMaterials = {
  files: CourseMaterialFile[];
  supported_uploads: SupportedUpload[];
};

type UploadResponse = CourseMaterials & {
  results: {
    unchanged: boolean;
    path: string;
    status: "uploaded" | "ignored" | "rejected";
    error?: string | null;
  }[];
};

export function listCourses() {
  return apiRequest<(Course | { id: string; error: string })[]>(
    "/courses",
    "Courses could not be loaded.",
  );
}

export function createCourse(input: CourseInput) {
  return apiRequest<Course>("/courses", "The course could not be created.", jsonPost(input));
}

export function updateCourse(courseId: string, input: Partial<CourseInput>) {
  return apiRequest<Course>(
    coursePath(courseId),
    "The course could not be saved.",
    jsonPost(input, "PATCH"),
  );
}

export async function deleteCourse(courseId: string) {
  await apiRequest(coursePath(courseId), "The course could not be deleted.", { method: "DELETE" });
}

export function listMaterials(courseId: string, signal?: AbortSignal) {
  return apiRequest<CourseMaterials>(
    `${coursePath(courseId)}/materials`,
    "Materials could not be loaded.",
    { signal },
  );
}

/** Uploads files in one multipart request; each part's filename is its relative path. */
export async function uploadMaterials(
  courseId: string,
  files: { file: File; path: string }[],
): Promise<UploadResponse> {
  const body = new FormData();
  for (const { file, path } of files) body.append("files", file, path);
  return apiRequest<UploadResponse>(`${coursePath(courseId)}/materials`, "Upload failed.", {
    method: "POST",
    body,
  });
}

export async function deleteMaterial(courseId: string, path: string) {
  const encoded = path.split("/").map(encodeURIComponent).join("/");
  await apiRequest(
    `${coursePath(courseId)}/materials/${encoded}`,
    "The file could not be deleted.",
    {
      method: "DELETE",
    },
  );
}

function coursePath(courseId: string) {
  return `/courses/${encodeURIComponent(courseId)}`;
}
