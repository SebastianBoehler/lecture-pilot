import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { MathText } from "./MathText";

describe("MathText blocks", () => {
  it("renders full markdown blocks with lists, tables, links, and math", () => {
    render(
      <div>
        <MathText
          highlightedText={null}
          mode="block"
          text={[
            "### Prerequisites",
            "",
            "* **Probability** with $P(C|x)$",
            "* `Python` basics",
            "",
            "| Skill | Why |",
            "| --- | --- |",
            "| Linear algebra | vectors |",
            "",
            "[Course page](https://example.com)",
          ].join("\n")}
        />
      </div>,
    );

    expect(screen.getByRole("heading", { name: "Prerequisites" })).toBeInTheDocument();
    expect(screen.getByText("Probability").closest("strong")).not.toBeNull();
    expect(screen.getByText("Python").tagName).toBe("CODE");
    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Course page" })).toHaveAttribute(
      "href",
      "https://example.com",
    );
    expect(document.querySelector(".katex")).not.toBeNull();
  });

  it("renders notebook code cells with a language label and copy control", async () => {
    const user = userEvent.setup();
    const writeText = vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue(undefined);
    const { container } = render(
      <MathText
        highlightedText={null}
        mode="block"
        text={"```python\ndef step(theta, gradient):\n    return theta - gradient\n```"}
      />,
    );

    const code = container.querySelector("pre code.language-python");
    expect(code).not.toBeNull();
    expect(code?.textContent).toContain("return theta - gradient");
    expect(screen.getByText("python")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith(
      "def step(theta, gradient):\n    return theta - gradient",
    );
    expect(screen.getByRole("button", { name: "Copied" })).toBeInTheDocument();
    expect(container.querySelector("script")).toBeNull();
  });

  it("highlights a useful prefix when the model returns a truncated phrase", () => {
    render(
      <p>
        <MathText
          highlightedText="Bayesian decision theory provides a framework for making optimal decisions when outcomes are unce..."
          text="Bayesian decision theory provides a framework for making optimal decisions when outcomes are uncertain."
        />
      </p>,
    );

    expect(document.querySelector(".phrase-highlight")?.textContent).toContain(
      "Bayesian decision theory provides a framework",
    );
  });
});
