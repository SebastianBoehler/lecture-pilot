import { apiUrl, jsonPost } from "../shared/api";
import { readApiError } from "../shared/apiError";
import { study } from "./api";
import type { Anchor } from "./types";
import type { CanvasCommand } from "./voice/voiceTypes";
export type TutorScope =
  { attempt_id: string; concept_id?: never } | { concept_id: string; attempt_id?: never };
export type Reply = { message: string; citations?: Anchor[]; history_id?: string };
type Event =
  | { type: "delta"; text: string }
  | { type: "result"; result: Reply }
  | { type: "error"; message: string }
  | { type: "activity"; tool: string; detail: string }
  | { type: "canvas"; command: CanvasCommand };

export class AttemptConsentRequired extends Error {}
export async function stream(
  cid: string,
  input: TutorScope & {
    message: string;
    history_id?: string;
    assisted?: boolean;
  },
  signal: AbortSignal,
  delta: (text: string) => void,
  failure: string,
  onCommand?: (command: CanvasCommand) => void,
) {
  const response = await fetch(apiUrl(study(cid) + "/tutor/stream"), {
    ...jsonPost(input),
    signal,
  });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    const message = readApiError(payload, failure);
    if (
      response.status === 409 &&
      payload?.attempt_id &&
      !payload.code &&
      !payload.mock_id &&
      !payload.worksheet_id &&
      input.concept_id &&
      !input.assisted
    )
      throw new AttemptConsentRequired(message);
    throw Error(message);
  }
  if (!response.body) throw Error(failure);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let draft = "";
  function parse(line: string) {
    const raw = line.trim();
    if (!raw || raw.startsWith(":") || raw.startsWith("event:")) return;
    const event = JSON.parse(raw.replace(/^data:\s*/, "")) as Event;
    if (event.type === "error") throw Error(event.message);
    if (event.type === "delta") {
      draft += event.text;
      delta(draft);
    }
    if (event.type === "canvas") onCommand?.(event.command); // text chat never acknowledges
    if (event.type === "result") return event.result;
  }
  try {
    while (true) {
      const chunk = await reader.read();
      buffer += decoder.decode(chunk.value, { stream: !chunk.done });
      const lines = buffer.split("\n");
      buffer = chunk.done ? "" : lines.pop()!;
      for (const line of lines) {
        const result = parse(line);
        if (result) return result;
      }
      if (chunk.done) throw Error(failure);
    }
  } finally {
    await reader.cancel();
  }
}
