import { apiUrl } from "./api";
import { readApiError } from "./apiError";

/** A non-2xx API response, carrying the backend's detail message and HTTP status. */
export class ApiRequestError extends Error {
  readonly status: number;
  readonly code?: string;
  readonly attemptId?: string;
  readonly mode?: string;

  constructor(payload: unknown, status: number, fallback: string) {
    // FastAPI nests a structured HTTPException under `detail`; Conflict handlers send it flat.
    const raw = payload as Record<string, unknown> | null;
    const nested = raw?.detail;
    const fields = (
      nested && typeof nested === "object" && !Array.isArray(nested) ? nested : raw
    ) as Record<string, unknown> | null;
    const failure =
      typeof fields?.code === "string" && fields.code.endsWith("_failed")
        ? fields.error
        : undefined;
    super(
      typeof failure === "string" && failure.trim() ? failure : readApiError(payload, fallback),
    );
    if (typeof fields?.code === "string") this.code = fields.code;
    if (typeof fields?.attempt_id === "string") this.attemptId = fields.attempt_id;
    if (typeof fields?.mode === "string") this.mode = fields.mode;
    this.name = "ApiRequestError";
    this.status = status;
  }
}

export function hasApiCode(
  error: Error | null,
  status: number,
  code: string,
): error is ApiRequestError {
  return error instanceof ApiRequestError && error.status === status && error.code === code;
}

/**
 * Sends a backend request and returns its JSON body (null when empty).
 * Callers validate or narrow the payload; `fallback` is shown when the backend gives no detail.
 */
export async function apiRequest<T = unknown>(
  path: string,
  fallback: string,
  init?: RequestInit,
): Promise<T> {
  const response = await fetch(apiUrl(path), init);
  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) throw new ApiRequestError(payload, response.status, fallback);
  return payload as T;
}
