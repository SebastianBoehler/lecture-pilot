import pytest

from lecturepilot.canvas.canvas_inline_code_math import latex_in_inline_code


@pytest.mark.parametrize(
    ("text", "span"),
    [
        ("Digits use `y \\in \\{0, \\ldots, 9\\}`.", "y \\in \\{0, \\ldots, 9\\}"),
        ("The rate is `\\alpha`.", "\\alpha"),
        ('Print with `print("a\\nb")` or call `h(x) = y`.', None),
        ("A fence ```python\nx = 1\n``` is not inline code.", None),
        ("Proper math: $y \\in \\{0, 1\\}$.", None),
    ],
)
def test_only_inline_code_holding_latex_counts_as_misplaced_math(text, span) -> None:
    assert latex_in_inline_code(text) == span
