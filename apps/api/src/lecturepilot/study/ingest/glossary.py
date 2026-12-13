"""Course abbreviations, read deterministically from open teaching pages.

Course material defines its short forms once ("Verteilungsdichtefunktion (VDF)") and then uses
them bare in exercise and exam stems. Calls that see only a stem (criteria, tagging) get the
expansions of the abbreviations that stem uses, so they never guess a meaning from another
field. Only open teaching pages are read: sealed material never contributes.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

# "<words> (ABBR)": 2-6 characters, starting upper case, at least two upper-case letters.
_DEFINITION = re.compile(
    r"((?:[^\W\d_][\w-]*\s+){0,3}[^\W\d_][\w-]*)\s*\(([A-ZÄÖÜ][A-Za-zÄÖÜ]{1,5})\)"
)
MAX_ENTRIES = 12


def _spells(phrase: str, abbr: str) -> bool:
    """The abbreviation's letters occur in order in the phrase ("VDF" in "Verteilungsdichte…")."""
    rest = iter(phrase.lower())
    return all(letter in rest for letter in abbr.lower())


def _expansion(words: str, abbr: str) -> str | None:
    """The shortest word suffix that starts with the first letter and spells the rest."""
    parts = words.split()
    for k in range(1, len(parts) + 1):
        phrase = " ".join(parts[-k:])
        if phrase[0].upper() == abbr[0] and len(phrase) > len(abbr) and _spells(phrase, abbr):
            return phrase
    return None


def abbreviations(texts: list[str]) -> dict[str, str]:
    """Abbreviation -> most frequent expansion; ties between expansions drop the entry."""
    seen: dict[str, Counter] = defaultdict(Counter)
    for text in texts:
        for words, abbr in _DEFINITION.findall(" ".join(text.split())):
            if sum(c.isupper() for c in abbr) < 2:
                continue
            expansion = _expansion(words, abbr)
            if expansion:
                seen[abbr][expansion] += 1
    out = {}
    for abbr, counts in seen.items():
        ranked = counts.most_common(2)
        if len(ranked) == 1 or ranked[0][1] > ranked[1][1]:
            out[abbr] = ranked[0][0]
    return out


def used_in(text: str, glossary: dict[str, str]) -> list[tuple[str, str]]:
    """Entries whose abbreviation occurs as a whole word in `text`, sorted, at most 12."""
    found = [
        (a, e) for a, e in glossary.items() if re.search(rf"(?<!\w){re.escape(a)}(?!\w)", text)
    ]
    return sorted(found)[:MAX_ENTRIES]


def glossary_lines(entries: list[tuple[str, str]]) -> str:
    return "\n".join(f"{abbr} = {expansion}" for abbr, expansion in entries)
