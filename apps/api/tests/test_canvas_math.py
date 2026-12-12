from __future__ import annotations

import pytest

from lecturepilot.canvas.canvas_markdown_blocks import block_to_markdown
from lecturepilot.canvas.canvas_models import CanvasBlock, CanvasSection
from lecturepilot.canvas.canvas_math import validate_section_math


def test_clean_aligned_display_equation_is_accepted_unchanged() -> None:
    formula = (
        r"\begin{aligned}"
        "\n"
        r"\mathcal{L}(\theta) &= \frac{1}{n}\sum_{i=1}^{n}(y_i-\hat{y}_i)^2 \\"
        "\n"
        r"\theta^\star &= \operatorname*{arg\,min}_{\theta}\mathcal{L}(\theta)"
        "\n"
        r"\end{aligned}"
    )
    section = _section_with_math(formula)

    validate_section_math(section)

    assert section.blocks[0].text == formula
    markdown = block_to_markdown(section.blocks[0])
    assert markdown.count("```math") == 1
    assert f"```math\n{formula}\n```" in markdown


@pytest.mark.parametrize(
    "formula",
    [
        r"w^\top x",
        r"f^\prime(x)",
        r"\mathop{\mathrm{argmin}}_w f(w)",
    ],
)
def test_portable_katex_transpose_and_operator_commands_are_accepted(formula: str) -> None:
    validate_section_math(_section_with_math(formula))


@pytest.mark.parametrize(
    ("formula", "error"),
    [
        (
            "```math\n" + r"p(y \mid x)=\frac{p(x \mid y)p(y)}{p(x)}" + "\n```",
            "raw LaTeX",
        ),
        (
            r"$\bar{g}_t=\alpha\bar{g}_{t-1}+(1-\alpha)g_t$. "
            "This average emphasizes recent gradients.",
            "raw LaTeX",
        ),
        (
            r"The state-value function is v_\pi(s)=\mathbb{E}[G_t \mid S_t=s].",
            "explanatory prose",
        ),
        (r"z=\mu+\epsilon\N(0,1)", "unsupported or course-specific"),
        (
            r"\newcommand{\Loss}{\mathcal{L}}\Loss(\theta)=0",
            "macro definitions",
        ),
    ],
)
def test_malformed_or_course_specific_math_is_rejected(formula: str, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        validate_section_math(_section_with_math(formula))


@pytest.mark.parametrize(
    ("formula", "error"),
    [
        (r"\frac{1}{n", "unbalanced braces"),
        (r"\begin{aligned} x &= y", r"unmatched \\begin\{aligned\}"),
        (
            r"\begin{aligned}\begin{matrix}x\end{aligned}\end{matrix}",
            "environment nesting must match",
        ),
    ],
)
def test_structurally_invalid_math_is_rejected(formula: str, error: str) -> None:
    with pytest.raises(ValueError, match=error):
        validate_section_math(_section_with_math(formula))


@pytest.mark.parametrize(
    "formula",
    [
        r"\frac{\{x\}}{1 + \sqrt{y}}",
        r"\begin{aligned}A &= \begin{pmatrix}1 & 0 \\ 0 & 1\end{pmatrix} \\ x &= y\end{aligned}",
    ],
)
def test_structurally_valid_math_is_accepted(formula: str) -> None:
    validate_section_math(_section_with_math(formula))


def test_qualified_program_identifiers_are_not_misclassified_as_prose() -> None:
    validate_section_math(
        _section_with_math(r"(p.X\le CTR.X)\land(p.X\ge CBL.X)\land(p.Y\le CTR.Y)")
    )


def test_word_identifiers_in_subscripts_are_not_misclassified_as_prose() -> None:
    validate_section_math(_section_with_math(r"v_{HK}(C) = \left(F_{in}(C) F_{out}(C)\right)^2"))


def test_word_identifiers_in_program_formulas_are_not_misclassified_as_prose() -> None:
    for formula in (r"\{I \land \neg(sum \le a)\}", r"I[sum \mapsto sum + k]"):
        validate_section_math(_section_with_math(formula))


def _section_with_math(formula: str) -> CanvasSection:
    return CanvasSection(
        id="risk-minimization",
        title="Risk minimization",
        source_ref="Lecture02.tex frame 8",
        blocks=[CanvasBlock(id="risk-equation", type="math", text=formula)],
    )
