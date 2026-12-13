"""Math notation in generated learner-visible text: the web app renders LaTeX only inside
`\\( \\)`, `\\[ \\]`, `$ $` or `$$ $$`, so a LaTeX command or a braced sub/superscript outside
them shows up as raw code ("p_{ij}", "\\frac{a}{b}")."""

from __future__ import annotations

import re

from lecturepilot.canvas.katex_commands import PORTABLE_KATEX_COMMANDS

_DELIMITED = re.compile(r"\$\$.*?\$\$|\\\[.*?\\\]|\\\(.*?\\\)|\$[^$\n]+?\$", re.DOTALL)
_BARE = re.compile(r"\\([A-Za-z]+)|[_^]\{")


def bare_latex(text: str) -> str | None:
    """The first LaTeX fragment outside math delimiters, or None. Only known math commands
    count, so a path (C:\\Users) or an escape (\\n) is not mistaken for LaTeX."""
    for found in _BARE.finditer(_DELIMITED.sub(" ", text)):
        if found.group(1) is None or found.group(1) in PORTABLE_KATEX_COMMANDS:
            return found.group(0)
    return None
