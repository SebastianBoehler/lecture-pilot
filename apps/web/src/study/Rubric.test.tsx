import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n/i18n";
import type { Reveal } from "./attemptTypes";
import type { Item } from "./types";
import { Reference } from "./Rubric";
import { item } from "./testStudy";

const task: Item = { ...item, form: "free_response", choices: [] };
function show(reveal: Reveal) {
  render(
    <I18nProvider locale="en" setLocale={vi.fn()}>
      <Reference item={task} reveal={reveal} />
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
