import { apiRequest } from "./apiRequest";
import { jsonPost } from "./api";
import type { Course, CourseLanguage, Lecture } from "./types";

/** Fields the owner sets when creating or editing a course. */
export type CourseInput = {
  title: string;
  language: CourseLanguage;
  exam_date?: string | null;
  daily_minutes?: number | null;
  exam_notes?: string | null;
};

type MaterialStatus = "uploaded" | "processing" | "ready" | "failed";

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

/** One file's outcome from a multipart upload; rejected files carry the server's reason. */
export type MaterialUploadResult = {
  path: string;
  status: "uploaded" | "rejected";
  kind?: string | null;
  size_bytes?: number | null;
  error?: string | null;
};

type ApiLecture = { id: string; title: string; date?: string | null };
type ApiLectureView = { lecture: ApiLecture; content_ready?: boolean };

export function listCourses() {
  return apiRequest<Course[]>("/courses", "Courses could not be loaded.");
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
): Promise<MaterialUploadResult[]> {
  const body = new FormData();
  for (const { file, path } of files) body.append("files", file, path);
  const payload = await apiRequest<{ results: MaterialUploadResult[] }>(
    `${coursePath(courseId)}/materials`,
    "Upload failed.",
    { method: "POST", body },
  );
  return payload.results;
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

export async function listLectures(courseId: string): Promise<Lecture[]> {
  const payload = await apiRequest<Array<ApiLecture | ApiLectureView>>(
    `${coursePath(courseId)}/lectures`,
    "Lessons could not be loaded.",
  );
  return payload.map((item) => {
    const lecture = "lecture" in item ? item.lecture : item;
    return {
      id: lecture.id,
      number: lectureNumber(lecture.id),
      title: lecture.title,
      date: lecture.date ?? null,
      contentReady: "lecture" in item ? Boolean(item.content_ready) : false,
    };
  });
}

function coursePath(courseId: string) {
  return `/courses/${encodeURIComponent(courseId)}`;
}

function lectureNumber(lectureId: string) {
  const match = lectureId.match(/(\d+)$/);
  return match ? match[1].padStart(2, "0") : lectureId.replace(/^lecture-/, "");
}
