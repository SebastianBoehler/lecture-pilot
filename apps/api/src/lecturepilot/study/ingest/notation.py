"""Math notation in generated learner-visible text: the web app renders LaTeX only inside
`\\( \\)`, `\\[ \\]`, `$ $` or `$$ $$`, so a LaTeX command or a braced sub/superscript outside
them shows up as raw code ("p_{ij}", "\\frac{a}{b}")."""

from __future__ import annotations

import re

_DELIMITED = re.compile(r"\$\$.*?\$\$|\\\[.*?\\\]|\\\(.*?\\\)|\$[^$\n]+?\$", re.DOTALL)
_BARE = re.compile(r"\\[A-Za-z]+|[_^]\{")


def bare_latex(text: str) -> str | None:
    """The first LaTeX fragment outside math delimiters, or None."""
    found = _BARE.search(_DELIMITED.sub(" ", text))
    return found.group(0) if found else None
