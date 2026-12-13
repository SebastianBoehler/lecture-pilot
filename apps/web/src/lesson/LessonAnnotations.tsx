import { useEffect, useState, type ReactNode } from "react";

import { apiUrl, readApiError } from "../shared/api";
import { CanvasAnnotationContext, type CanvasAnnotation } from "../canvas/canvasAnnotationContext";

export function LessonAnnotations({
  courseId,
  lectureId,
  revision,
  children,
}: {
  courseId: string;
  lectureId: string;
  revision: number;
  children: ReactNode;
}) {
  const [annotations, setAnnotations] = useState<CanvasAnnotation[]>([]);
  const [error, setError] = useState<string | null>(null);
  const path = `/courses/${courseId}/lectures/${lectureId}/annotations`;

  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const response = await fetch(apiUrl(path));
        const payload = await response.json();
        if (!response.ok)
          throw new Error(readApiError(payload, "Annotations could not be loaded."));
        if (!Array.isArray(payload)) throw new Error("Annotation response is invalid.");
        if (!cancelled) {
          setAnnotations(payload);
          setError(null);
        }
      } catch (reason) {
        if (!cancelled) {
          setAnnotations([]);
          setError(reason instanceof Error ? reason.message : "Annotations could not be loaded.");
        }
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [path, revision]);

  async function remove(id: string) {
    const response = await fetch(apiUrl(`${path}/${id}`), { method: "DELETE" });
    if (!response.ok)
      throw new Error(readApiError(await response.json(), "Annotation could not be deleted."));
    setAnnotations((current) => current.filter((note) => note.id !== id));
  }

  return (
    <CanvasAnnotationContext.Provider value={{ annotations, remove }}>
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      {children}
    </CanvasAnnotationContext.Provider>
  );
}
