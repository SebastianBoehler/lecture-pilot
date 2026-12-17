import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/i18n";
import { item, mock } from "./testStudy";
import { emptyDraft } from "./AnswerEditor";
import { useExamAnswers } from "./useExamAnswers";

afterEach(() => vi.useRealTimers());

function setup() {
  vi.useFakeTimers();
  const client = new QueryClient();
  const puts: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (_url: string, { body }: { body: FormData }) => {
      puts.push(String(body.get("markdown") || body.get("numeric")));
      return Response.json({ images: [] });
    }),
  );
  const exam = { ...mock, items: [item, { ...item, id: "j" }] };
  const view = renderHook(() => useExamAnswers("/mock", exam), {
    wrapper: ({ children }) => (
      <QueryClientProvider client={client}>
        <I18nProvider locale="en" setLocale={() => undefined}>
          {children}
        </I18nProvider>
      </QueryClientProvider>
    ),
  });
  return { ...view, puts, client };
}

it("debounces before queuing mutations and flushes every question on submit", async () => {
  const { result, client, puts } = setup();
  act(() => {
    for (const markdown of ["a", "ab", "abc"])
      result.current.edit("i", { ...emptyDraft(), markdown });
    result.current.edit("j", { ...emptyDraft(), numeric: "2" });
  });
  expect(client.isMutating()).toBe(0);
  await act(async () => expect(await result.current.settle()).toEqual([]));
  expect(puts).toEqual(["abc", "2"]);
  await act(async () => vi.advanceTimersByTimeAsync(500));
  expect(puts).toHaveLength(2);
});

it("resets the delay on each edit and flushes unsaved text on navigation", async () => {
  const { result, puts, unmount } = setup();
  act(() => result.current.edit("i", { ...emptyDraft(), markdown: "a" }));
  await act(async () => vi.advanceTimersByTimeAsync(200));
  act(() => result.current.edit("i", { ...emptyDraft(), markdown: "ab" }));
  await act(async () => vi.advanceTimersByTimeAsync(200));
  expect(puts).toEqual([]);
  await act(async () => unmount());
  expect(puts).toEqual(["ab"]);
});
