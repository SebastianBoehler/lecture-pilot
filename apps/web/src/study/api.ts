import { apiUrl, jsonPost } from "../shared/api";
import { readApiError } from "../shared/apiError";
import { ApiRequestError, apiRequest } from "../shared/apiRequest";
import { pollUntil, isTransientPollResponse, retryAfterMs } from "../shared/polling";
import type { Draft } from "./attemptTypes";

export const id = encodeURIComponent;
export const course = (cid: string) => "/courses/" + id(cid);
export const study = (cid: string) => course(cid) + "/study";
export const knowledge = (cid: string) => course(cid) + "/knowledge";
export const attemptPath = (cid: string, aid: string) => study(cid) + "/attempts/" + id(aid);
export function write<T>(path: string, body: unknown = {}, method = "POST") {
  return apiRequest<T>(
    path,
    "HTTP",
    body instanceof FormData ? { method, body } : jsonPost(body, method),
  );
}
export function multipart(answer: Draft, key: string) {
  const data = new FormData();
  data.set("idempotency_key", key);
  data.set("could_not_start", String(answer.could_not_start));
  data.set("markdown", answer.markdown ?? "");
  if (answer.choice) data.set("choice", answer.choice);
  if (answer.numeric) data.set("numeric", answer.numeric);
  if (answer.ordering) data.set("ordering", JSON.stringify(answer.ordering));
  for (const file of answer.images) data.append("images[]", file);
  return data;
}

export function follow<T>(
  path: string,
  signal: AbortSignal,
  pending: (v: T) => boolean,
  update: (v: T) => void,
) {
  return pollUntil<T>({
    signal,
    initialDelayMs: 1000,
    maxDelayMs: 10000,
    timeoutMs: 1800000,
    poll: async () => {
      const response = await fetch(apiUrl(path), { signal });
      if (isTransientPollResponse(response))
        return { done: false, retryAfterMs: retryAfterMs(response) };
      if (!response.ok)
        throw new ApiRequestError(
          readApiError(await response.json().catch(() => null), "HTTP"),
          response.status,
        );
      const value = await response.json();
      signal.throwIfAborted();
      if (!pending(value)) return { done: true, value };
      update(value);
      return { done: false };
    },
  });
}
