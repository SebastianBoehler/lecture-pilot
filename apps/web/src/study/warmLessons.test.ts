import { act, renderHook } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { entry } from "./testStudy";
import { useWarmLessons } from "./warmLessons";

it.each([
  [502, 1],
  [409, 2],
])("only retries blocked lessons on remount after %s", async (status, count) => {
  const fetch = vi.fn(async () =>
    Response.json(
      { detail: { code: status === 502 ? "lesson_failed" : "exam_conditions" } },
      { status },
    ),
  );
  vi.stubGlobal("fetch", fetch);
  const mount = () =>
    renderHook(() => useWarmLessons("course" + status, [{ ...entry, kind: "lesson" }]));
  const first = mount();
  await act(async () => first.unmount());
  mount();
  expect(fetch).toHaveBeenCalledTimes(count);
});
