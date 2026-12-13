"""Anchor validation: a cited quote must occur (fuzzily) on the cited extracted page."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

# Letters and digits are separate tokens: "m2" and "m 2" (a set-off subscript) match.
_TOKEN = re.compile(r"[^\W\d_]+|\d+", re.UNICODE)
# Some PDF text layers emit each math glyph twice as a Mathematical Alphanumeric Symbol
# ("𝐴𝐴(𝑡𝑡)" for "A(t)"); collapse the pair, then NFKC folds it to the plain letter.
_DOUBLED_MATH = re.compile(r"([\U0001D400-\U0001D7FF])\1")
MIN_TOKENS = 2
MATCH_RATIO = 0.8
# Extracted formulas are often reordered, so a formula's window may be about twice the
# quote; prose keeps a same-length window, where extra room would admit unrelated sentences.
WINDOW_SLACK = 2
WINDOW_EXTRA = 4
SLACK_MIN_TOKENS = 4  # "x = 2" stays strict: a wide window would find "x" and "2" anywhere
_FORMULA = re.compile(r"[=<>≤≥≠+−*/^_∑∫√∞|\\]")


def tokens(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", _DOUBLED_MATH.sub(r"\1", text))
    return [t.lower() for t in _TOKEN.findall(text)]


def quote_on_page(quote: str, page_text: str) -> bool:
    """True when ≥80% of the quote's tokens occur in one window of the page: the quote's
    length for prose, about twice it for a formula."""
    wanted = tokens(quote)
    if len(wanted) < MIN_TOKENS:
        return False
    page = tokens(page_text)
    if not page:
        return False
    target = Counter(wanted)
    loose = len(wanted) >= SLACK_MIN_TOKENS and _FORMULA.search(quote)
    slack = len(wanted) * WINDOW_SLACK + WINDOW_EXTRA if loose else len(wanted)
    size = min(slack, len(page))
    window = Counter(page[:size])
    need = MATCH_RATIO * len(wanted)

    def score() -> int:
        return sum(min(count, window[token]) for token, count in target.items())

    best = score()
    for index in range(size, len(page)):
        if best >= need:
            return True
        window[page[index]] += 1
        window[page[index - size]] -= 1
        best = max(best, score())
    return best >= need
