import { expect, test } from "@playwright/test";

test("the built home page and local API share one origin", async ({ page }) => {
  const errors: Error[] = [];
  page.on("pageerror", (error) => errors.push(error));
  await page.goto("/");
  await expect(page).toHaveTitle(/LecturePilot/);
  await expect(page.locator("#root")).toContainText(/\S/);
  const courses = await page.evaluate(async () => (await fetch("/api/courses")).json());
  expect(courses).toEqual([]);
  expect(errors).toEqual([]);
});
