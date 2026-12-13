import { expect, it } from "vitest";
import { plainStem } from "./AnswerEditor";

it("drops math delimiters and TeX backslashes from a spoken stem", () => {
  expect(plainStem("Which $\\alpha$ makes $f(x) = x^2$ convex?")).toBe(
    "Which alpha makes f(x) = x^2 convex?",
  );
  expect(plainStem("Pick \\(\\frac{1}{2}\\) or $$x$$")).toBe("Pick frac{1}{2} or x");
  expect(plainStem("Choose the slope")).toBe("Choose the slope");
});
