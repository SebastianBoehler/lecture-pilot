import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import App from "../App";
import { mockLocalApi } from "../shared/testFixtures";

export const cid = "ml-basics";
export const root = "/courses/" + cid;
export const item = {
  id: "i",
  stem: "Choose the slope",
  choices: [
    { id: "a", text: "Increasing" },
    { id: "b", text: "Decreasing" },
  ],
  form: "mcq",
  subparts: [],
  anchors: [],
  concept_ids: ["c"],
  est_minutes: 3,
};
export const attempt = {
  attempt_id: "a",
  stage: "issued",
  mode: "new",
  self_mark: "pending",
  correction_allowed: false,
  item,
  help_used: [],
  help: [],
  variant: "standard",
};
export const grade = {
  status: "done",
  grader: "model",
  verdicts: [],
  score: 0,
  max_score: 1,
  named_error: "Sign inversion",
  error_severity: "major",
  correction_hint: "Check the sign",
  uncertain: false,
  disputed: false,
};
export const reveal = {
  criteria: [{ id: "s", text: "Correct sign", points: 1 }],
  reference_markdown: "Secret solution",
  correct_choice: "b",
  option_explanations: { a: "Sign is wrong", b: "Slope is negative" },
};
export const concept = {
  id: "c",
  title: "Slopes",
  summary: "Change over time",
  exam_weight: 0.3,
  evidence_state: "untested",
  counts: { attempts: 0, unaided_passes: 0, failures: 0 },
  item_count: 1,
  owner_flags: {},
};
export function open(
  path: string,
  handle: (path: string, method: string, body: unknown) => unknown,
  mocks: unknown[] = [],
) {
  const base = mockLocalApi();
  const fetch = vi.fn(async (url: string, init?: RequestInit) => {
    const route = new URL(url, window.location.href).pathname.replace(/^\/api(?=\/)/, "");
    if (["/courses", "/me/learning-profile"].includes(route)) return base(url, init);
    if (route === root + "/study/mocks" && (!init?.method || init.method === "GET"))
      return Response.json({ mocks });
    const data = await handle(
      route.startsWith(root) ? route.slice(root.length) : route,
      init?.method ?? "GET",
      typeof init?.body === "string" ? JSON.parse(init.body) : init?.body,
    );
    if (data instanceof Response) return data;
    if (data === undefined) throw Error("Unexpected " + route);
    return data === null ? new Response(null, { status: 204 }) : Response.json(data);
  });
  vi.stubGlobal("fetch", fetch);
  window.history.replaceState({}, "", path);
  const user = userEvent.setup();
  const view = render(<App />);
  const click = async (name: string | RegExp) =>
    user.click(await screen.findByRole("button", { name }));
  return { user, click, fetch, ...view };
}
