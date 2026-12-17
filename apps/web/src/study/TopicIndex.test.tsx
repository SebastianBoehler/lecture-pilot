import { expect, it } from "vitest";
import { screen, within } from "@testing-library/react";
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

it("records how likely an area and a topic are examined", async () => {
  const posted: unknown[] = [];
  const area = { id: "ar", title: "Calculus", exam_weight: 0.6, concept_count: 2, order: 0 };
  const members = [
    { ...concept, area_id: "ar" },
    { ...concept, id: "b", title: "Functions", area_id: "ar" },
  ];
  const { click, user, fetch } = open(root + "/map", (url, method, body) => {
    if (url === "/knowledge/concepts") return { concepts: members, edges: [] };
    if (url === "/knowledge/areas") return { areas: [area] };
    if (url === "/study/overrides" && method === "POST") {
      posted.push(body);
      return null;
    }
    return { items: [] };
  });
  await click(/Calculus/);
  expect(fetch.mock.calls.filter(([url]) => url.endsWith("/knowledge/concepts"))).toHaveLength(1);
  const areaGroup = await screen.findByRole("group", {
    name: "How likely is this area in the exam?",
  });
  await user.click(within(areaGroup).getByRole("button", { name: "Unlikely" }));
  await click(/Functions/);
  const topic = await screen.findByRole("group", { name: "How likely is this topic in the exam?" });
  await user.click(within(topic).getByRole("button", { name: "Core" }));
  expect(posted).toContainEqual({
    kind: "set_relevance",
    concept_ids: ["c", "b"],
    relevance: "unlikely",
  });
  expect(posted).toContainEqual({ kind: "set_relevance", concept_ids: ["b"], relevance: "core" });
});
