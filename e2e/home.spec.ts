import { execFileSync } from "node:child_process";
import { delimiter } from "node:path";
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

test("a confident mistake gets feedback and no mastery credit", async ({ page, baseURL }) => {
  const course = execFileSync(
    "uv",
    ["run", "--project", "apps/api", "--locked", "python", "e2e/seed_study.py"],
    {
      encoding: "utf8",
      env: { ...process.env, PYTHONPATH: ["apps/api/src", "apps/api/tests"].join(delimiter) },
    },
  ).trim();
  const path = "/courses/" + course;
  const errors: Error[] = [];
  page.on("pageerror", (error) => errors.push(error));
  const response = await page.request.post("/api" + path + "/study/attempts", {
    headers: { Origin: baseURL! },
    data: { item_id: "mcq-one", mode: "new" },
  });
  expect(response.ok(), await response.text()).toBe(true);
  const attempt = await response.json();
  expect(JSON.stringify(attempt)).not.toContain("SECRET");
  await page.goto(path + "/attempts/" + attempt.attempt_id);
  await page.getByRole("radio", { name: "Quadratic" }).check();
  await page.getByRole("button", { name: "Commit answer" }).click();
  const rating = page.getByRole("button", { name: /Very sure/ });
  await expect(rating).toBeVisible();
  await expect(page.locator("body")).not.toContainText("SECRET");
  await rating.click();
  await expect(page.getByText("0 / 1 · Answer key")).toBeVisible();
  await expect(page.getByText(/What made your answer seem right/)).toBeVisible();
  await page.goto(path + "/progress");
  await expect(page.getByLabel("Attempted", { exact: true })).toHaveAttribute("value", /^0\.[1-9]/);
  for (const label of ["Solved alone", "Mastered after delay"]) {
    await expect(page.getByLabel(label, { exact: true })).toHaveAttribute("value", "0");
  }
  await expect(page.locator("body")).not.toContainText("SECRET sealed stem");
  expect(errors).toEqual([]);
});
