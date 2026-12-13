import { expect, it } from "vitest";
import { screen } from "@testing-library/react";
import { concept, open, root } from "./testStudy";

it("starts at a prerequisite and searches across groups without generating lessons", async () => {
  const { user, click, fetch } = open(root + "/map", (url) =>
    url === "/knowledge/concepts"
      ? {
          concepts: [concept, { ...concept, id: "b", title: "Functions" }],
          edges: [{ from: "b", to: concept.id, kind: "prerequisite" }],
        }
      : { items: [] },
  );
  const search = await screen.findByRole("searchbox");
  expect(screen.getByRole("heading", { name: "Functions" })).toBeVisible();
  await user.type(search, "SLOP");
  expect(screen.queryByRole("button", { name: /Functions.*%/ })).toBeNull();
  await click(/Slopes.*30%/);
  expect(screen.getByRole("heading", { name: "Slopes" })).toBeVisible();
  await click(/Requires · Functions/);
  expect(screen.getByRole("heading", { name: "Functions" })).toBeVisible();
  expect(fetch.mock.calls.some(([url]) => String(url).includes("/lessons/"))).toBe(false);
});
