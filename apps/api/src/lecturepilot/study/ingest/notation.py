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


# Model JSON can eat a LaTeX command's backslash: `\f` of \frac decodes to U+000C, `\b` of
# \beta to U+0008, `\t` of \to to a tab, and some outputs carry a stray token (U+0005 before
# "Omega", ANSI bold). Extracted page text carries no control characters, so any C0 control
# but a newline is damage; a tab only indents a code line and `\r` only ends one (`\r\n`).
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]|(?<=[^\n\t])\t|\r(?!\n)")
# An even run of backslashes before a math command or `(`/`)` is over-escaped JSON ("\\cap"
# renders as a line break and "cap"). An odd run is a row break plus a command ("\\\hline").
_DOUBLED = re.compile(r"(?<!\\)((?:\\\\)+)([A-Za-z]+|[()])")
HOW_TO_WRITE = "write LaTeX commands with one backslash, e.g. \\frac, \\Omega"


def garbled(text: str) -> str | None:
    """A finding for the first garbled math fragment (a control character or a doubled
    backslash), saying what to write instead; None for clean text, including multi-line."""
    if found := _CONTROL.search(text):
        after = text[found.end() : found.end() + 12]
        return (
            f"control character U+{ord(found.group()):04X} before {after!r} (a LaTeX command "
            f"lost its backslash); {HOW_TO_WRITE}"
        )
    for found in _DOUBLED.finditer(text):
        name = found.group(2)
        if name in ("(", ")") or name in PORTABLE_KATEX_COMMANDS:
            return f"{found.group()!r} has a doubled backslash; {HOW_TO_WRITE}"
    return None


def check_texts(value: object, where: str = "") -> None:
    """Raise ValueError naming the first string field anywhere in `value` that is garbled."""
    if isinstance(value, str):
        if finding := garbled(value):
            raise ValueError(f"{where or 'text'}: {finding}")
    elif isinstance(value, dict):
        for key, item in value.items():
            check_texts(item, f"{where}.{key}" if where else str(key))
    elif isinstance(value, list):
        for n, item in enumerate(value):
            check_texts(item, f"{where}[{n}]")
