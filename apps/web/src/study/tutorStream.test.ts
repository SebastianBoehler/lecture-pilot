import { expect, it, vi } from "vitest";
import { stream } from "./tutorStream";

it("passes canvas commands from the text stream on without acknowledging them", async () => {
  const command = {
    id: "k",
    seq: 1,
    type: "open_lesson",
    payload: { concept_id: "c", revision: "r", title: "T" },
  };
  const fetch = vi.fn(
    async () =>
      new Response(
        [
          JSON.stringify({ type: "delta", text: "See " }),
          JSON.stringify({ type: "canvas", command }),
          JSON.stringify({ type: "result", result: { message: "See this" } }),
        ].join("\n") + "\n",
      ),
  );
  vi.stubGlobal("fetch", fetch);
  const onCommand = vi.fn();
  const result = await stream(
    "course",
    { concept_id: "c", message: "Why?" },
    new AbortController().signal,
    () => undefined,
    "failed",
    onCommand,
  );
  expect(result).toEqual({ message: "See this" });
  expect(onCommand).toHaveBeenCalledWith(command);
  expect(fetch).toHaveBeenCalledTimes(1); // no ack request
});
