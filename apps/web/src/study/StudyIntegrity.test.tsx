import { expect, it, vi } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import { attempt, grade, item, mock, open, root, submitted } from "./testStudy";

it("confirms only the final submit, leaving a cancelled review editable", async () => {
  const confirm = vi.fn().mockReturnValue(false);
  vi.stubGlobal("confirm", confirm);
  const { click, fetch } = open(root + "/mocks/m", () => mock);
  await click("Review & finish");
  expect(confirm).not.toHaveBeenCalled();
  await click("Submit exam");
  expect(confirm).toHaveBeenCalledTimes(1);
  expect(fetch.mock.calls.some(([url]) => url.endsWith("/submit"))).toBe(false);
  await click("Back to answers");
  expect(screen.getByLabelText("Increasing")).toBeEnabled();
});

it.each(["numeric", "mcq"])("submits working alongside %s", async (form) => {
  let answer: FormData | undefined;
  const { click, user } = open(root + "/attempts/a", (url, method, data) => {
    if (method === "POST") answer = data as FormData;
    return { ...attempt, item: { ...item, form } };
  });
  if (form === "numeric") await user.type(await screen.findByLabelText("Numeric answer"), "3");
  else await user.click(await screen.findByLabelText("Increasing"));
  await user.type(screen.getByLabelText("Working (optional)"), "1+2");
  await click("Commit answer");
  await waitFor(() => expect(answer?.get("markdown")).toBe("1+2"));
  expect(answer?.get(form === "numeric" ? "numeric" : "choice")).toBe(
    form === "numeric" ? "3" : "a",
  );
});

it("never displays a total for an uncertain score", async () => {
  const exam = submitted(mock);
  open(root + "/mocks/m", () => ({
    ...exam,
    summary: { ...exam.summary, unresolved_items: 1, unresolved_item_ids: [item.id] },
    results: [{ ...exam.results[0], grade: { ...grade, uncertain: true } }],
  }));
  expect(await screen.findByText(/Result incomplete/)).toBeVisible();
  expect(screen.queryByText(/Total ·/)).toBeNull();
});
it("keeps anchors out of the attempt until the reveal", async () => {
  const linked = {
    ...attempt,
    item: { ...item, anchors: [{ path: "notes.pdf", page: 5, material_digest: "opaque" }] },
  };
  const first = open(root + "/attempts/a", () => linked);
  await screen.findByText("Commit answer");
  expect(screen.queryByText("notes.pdf")).toBeNull();
  first.unmount();
  const exam = submitted(mock);
  const { user } = open(root + "/attempts/a", () => ({ ...exam.results[0], item: linked.item }));
  await user.click(await screen.findByText(/Sources/));
  expect(screen.getByText("notes.pdf")).toBeVisible();
});
