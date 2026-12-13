"""Anchor validation: a cited quote must occur (fuzzily) on the cited extracted page."""

from __future__ import annotations

import re
from collections import Counter

_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
MIN_TOKENS = 2
MATCH_RATIO = 0.8


def tokens(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text)]


def quote_on_page(quote: str, page_text: str) -> bool:
    """True when ≥80% of the quote's tokens occur in one same-length window of the page."""
    wanted = tokens(quote)
    if len(wanted) < MIN_TOKENS:
        return False
    page = tokens(page_text)
    if not page:
        return False
    target = Counter(wanted)
    size = min(len(wanted), len(page))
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
