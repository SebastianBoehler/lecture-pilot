"""Localise the planner's English messages for `?locale=de`.

The planner writes plain English with titles, never raw item, attempt or family ids. Each
template below matches one message the planner can produce; a message without a template
stays English (and a test keeps the table complete).
"""

from __future__ import annotations

import re

_T = "'(?P<t>[^']*)'"
UNBUILT = "Upload material and build the knowledge base to get a plan."
_TEMPLATES: list[tuple[str, str]] = [
    (
        re.escape(UNBUILT),
        "Lade Material hoch und baue die Wissensbasis auf, um einen Plan zu erhalten.",
    ),
    (
        rf"No problem is available to check the prerequisites of {_T}; its review goes ahead",
        "Für die Voraussetzungen von „{t}“ gibt es keine Prüfaufgabe; die Wiederholung findet statt.",
    ),
    (
        r"An open attempt cannot be resumed: its problem was revised or withdrawn\.",
        "Ein offener Versuch kann nicht fortgesetzt werden: die Aufgabe wurde geändert oder "
        "zurückgezogen.",
    ),
    (
        rf"Review of {_T} waits for the open prerequisite check: finish it first",
        "Die Wiederholung von „{t}“ wartet auf die offene Voraussetzungsprüfung: schließe sie "
        "zuerst ab.",
    ),
    (
        rf"Review of {_T} waits for the prerequisite check on '(?P<u>[^']*)' planned today",
        "Die Wiederholung von „{t}“ wartet auf die heute geplante Prüfung zu „{u}“.",
    ),
    (
        rf"Review of {_T} waits for a prerequisite check on '(?P<u>[^']*)' \(one check at a time\)",
        "Die Wiederholung von „{t}“ wartet auf eine Prüfung zu „{u}“ (eine Prüfung nach der "
        "anderen).",
    ),
    (
        r"Today's prerequisite check also serves as a same-day rehearsal\.",
        "Die heutige Voraussetzungsprüfung dient zugleich als Wiederholung am selben Tag.",
    ),
    (
        r"An open attempt needs (?P<n>\d+) min beyond today's budget: finish it when you have "
        r"time\.",
        "Ein offener Versuch braucht {n} Min. über das heutige Budget hinaus: schließe ihn ab, "
        "wenn du Zeit hast.",
    ),
    (r"Exam is today: no new work planned\.", "Heute ist die Prüfung: nichts Neues geplant."),
    (r"Exam date has passed: nothing planned\.", "Der Prüfungstermin ist vorbei: nichts geplant."),
    (
        r"About (?P<s>\d+) min already done today; (?P<f>\d+) of (?P<m>\d+) min left\.",
        "Heute schon etwa {s} Min. gelernt; {f} von {m} Min. übrig.",
    ),
    (
        r"Placement is optional: skip it to start with worked examples instead\."
        r"(?: (?P<k>\d+) more check\(s\) did not fit today\.)?",
        "Die Einstufung ist freiwillig: überspringe sie, um mit Lösungsbeispielen zu beginnen."
        "{k_note}",
    ),
    (
        rf"The prerequisite check on {_T} did not fit today's minutes; reviews of (?P<w>.+) "
        r"wait for it\.",
        "Die Prüfung zu „{t}“ passte heute nicht ins Budget; die Wiederholungen von {w} warten "
        "darauf.",
    ),
    (
        r"Last study day: review first, keep new material light, sleep well\.",
        "Letzter Lerntag: zuerst wiederholen, wenig Neues, gut schlafen.",
    ),
    (
        r"Triage: today's (?P<f>\d+) min do not fit everything; displaced (?P<n>\d+) review\(s\) "
        r"\((?P<d>\d+) min\) and (?P<o>\d+) other task\(s\) \((?P<m>\d+) min\)\.",
        "Auswahl: die heutigen {f} Min. reichen nicht für alles; verschoben: {n} "
        "Wiederholung(en) ({d} Min.) und {o} weitere Aufgabe(n) ({m} Min.).",
    ),
    (
        r"At (?P<m>\d+) min/day, (?P<n>\d+) topic\(s\) \(exam weight (?P<w>[^)]+)\) will not be "
        r"reached before the exam: (?P<titles>.+)",
        "Bei {m} Min./Tag werden {n} Thema/Themen (Prüfungsgewicht {w}) vor der Prüfung nicht "
        "erreicht: {titles}",
    ),
    (
        r"(?P<n>\d+) flagged problem\(s\) are left out of the sealed paper\.",
        "{n} gemeldete Aufgabe(n) fehlen in der versiegelten Klausur.",
    ),
    (
        r"Sealed paper \((?P<e>\d+) min\) is reserved for (?P<a>\S+) to (?P<b>\S+)\.",
        "Die versiegelte Klausur ({e} Min.) ist für {a} bis {b} reserviert.",
    ),
    (
        r"The sealed-paper window \((?P<a>\S+) to (?P<b>\S+)\) passed; the paper stays sealed\.",
        "Das Zeitfenster der versiegelten Klausur ({a} bis {b}) ist vorbei; sie bleibt versiegelt.",
    ),
    (
        r"Sealed paper needs (?P<e>\d+) min under exam conditions; set aside the time on a day "
        r"before (?P<b>\S+)\.",
        "Die versiegelte Klausur braucht {e} Min. unter Prüfungsbedingungen; plane die Zeit an "
        "einem Tag vor dem {b} ein.",
    ),
]
_COMPILED = [(re.compile(pattern + "$"), german) for pattern, german in _TEMPLATES]


def localise(message: str, locale: str) -> str:
    if locale != "de":
        return message
    for pattern, german in _COMPILED:
        match = pattern.match(message)
        if match is None:
            continue
        values = {k: v or "" for k, v in match.groupdict().items()}
        k = values.get("k")
        values["k_note"] = f" {k} weitere Prüfung(en) passten heute nicht." if k else ""
        return german.format(**values)
    return message
