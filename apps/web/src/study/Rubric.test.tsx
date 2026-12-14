import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/i18n";
import type { Reveal } from "./attemptTypes";
import type { Item } from "./types";
import { Reference } from "./Rubric";
import { item } from "./testStudy";

const task: Item = { ...item, form: "free_response", choices: [] };
function show(reveal: Reveal, points = false, marked = false) {
  render(
    <I18nProvider locale="en" setLocale={vi.fn()}>
      <Reference item={task} reveal={reveal} points={points} marked={marked} />
    </I18nProvider>,
  );
}

it("says so when the materials hold no worked solution", () => {
  show({ criteria_source: "generated", criteria: [] });
  expect(screen.getByText(/no worked solution for this task/)).toBeVisible();
});

it("shows no placeholder next to a reference", () => {
  show({ criteria_source: "reference", criteria: [], reference_markdown: "x = 2" });
  expect(screen.queryByText(/no worked solution/)).toBeNull();
});

it("lists what a complete answer contains when nothing else shows it", () => {
  const criteria = [{ id: "k1", text: "Names the sample space", points: 1, required: true }];
  show({ criteria_source: "generated", criteria }, true);
  expect(screen.getByText(/A complete answer contains/)).toBeVisible();
  expect(screen.getByText("Names the sample space")).toBeVisible();
  expect(screen.queryByText(/Mark your answer against the checklist/)).toBeNull();
});

it("does not ask for a self-mark that is already saved", () => {
  show({ criteria_source: "generated", criteria: [] }, false, true);
  expect(screen.getByText(/no worked solution for this task/)).toBeVisible();
  expect(screen.queryByText(/Mark your answer/)).toBeNull();
});
