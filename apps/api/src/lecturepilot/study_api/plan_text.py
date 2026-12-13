"""Learner-facing labels and reasons for plan entries, in English and German.

Built from the entry's structured fields, never by parsing the planner's English reason.
Entries with `hide_method_title` get neutral text: no method, concept title, family id or
error type ("Mixed problem 3").
"""

from __future__ import annotations

from lecturepilot.study.plan_models import PlanEntry

TEXT = {
    "en": {
        "resume": ("Continue where you left off", "Resume the attempt you started on {started}."),
        "resume_hidden": ("Continue a problem", "Resume the attempt you started on {started}."),
        "review": ("Mixed problem {n}", "Spaced review that is due today{overdue}."),
        "mixed": ("Mixed problem {n}", "Exam-style mixed practice."),
        "error_review": ("Mistake review", "Revisit earlier mistakes before the exam."),
        "learn": ("New: {title}", "Study the worked example first, then try one yourself."),
        "learn_lesson": ("New: {title}", "Read the lesson page first, then try one yourself."),
        "lesson": ("Lesson: {title}", "No practice problem yet: read the lesson page."),
        "probe": ("Check: {title}", "Two misses in a row: check this prerequisite first."),
        "placement": ("Placement: {title}", "A short diagnostic so the plan starts from you."),
        "mock": ("Mock exam", "Timed mock exam of about {minutes} minutes."),
        "sealed_mock": ("Sealed past paper", "Your reserved past paper under exam conditions."),
        "resume_mock": ("Resume your mock exam", "Your mock exam is still open."),
        "resume_sealed": ("Resume the sealed paper", "Your sealed paper is still open."),
        "resume_worksheet": ("Resume your worksheet", "Finish and grade your printed worksheet."),
        "overdue": " (overdue by {days} days)",
        "displaced": "Did not fit into today's time.",
    },
    "de": {
        "resume": ("Weitermachen", "Setze den am {started} begonnenen Versuch fort."),
        "resume_hidden": ("Aufgabe fortsetzen", "Setze den am {started} begonnenen Versuch fort."),
        "review": ("Gemischte Aufgabe {n}", "Wiederholung mit Abstand, heute fällig{overdue}."),
        "mixed": ("Gemischte Aufgabe {n}", "Gemischte Übung im Prüfungsformat."),
        "error_review": ("Fehlerrückblick", "Frühere Fehler vor der Prüfung noch einmal angehen."),
        "learn": ("Neu: {title}", "Erst das Lösungsbeispiel lesen, dann selbst versuchen."),
        "learn_lesson": ("Neu: {title}", "Erst die Lektion lesen, dann selbst versuchen."),
        "lesson": ("Lektion: {title}", "Noch keine Übungsaufgabe: lies die Lektion."),
        "probe": ("Check: {title}", "Zweimal daneben: prüfe zuerst diese Voraussetzung."),
        "placement": ("Einstufung: {title}", "Kurze Diagnose, damit der Plan bei dir ansetzt."),
        "mock": ("Probeklausur", "Probeklausur auf Zeit, etwa {minutes} Minuten."),
        "sealed_mock": (
            "Versiegelte Altklausur",
            "Deine reservierte Altklausur unter Prüfungsbedingungen.",
        ),
        "resume_mock": ("Probeklausur fortsetzen", "Deine Probeklausur ist noch offen."),
        "resume_sealed": ("Versiegelte Klausur fortsetzen", "Deine versiegelte Klausur ist offen."),
        "resume_worksheet": (
            "Arbeitsblatt fortsetzen",
            "Schließe dein gedrucktes Arbeitsblatt ab und bewerte es.",
        ),
        "overdue": " (seit {days} Tagen überfällig)",
        "displaced": "Hat heute nicht mehr in die Zeit gepasst.",
    },
}


def locale_of(value: str | None) -> str:
    return "de" if (value or "").lower().startswith("de") else "en"


def entry_text(
    entry: PlanEntry, locale: str, *, number: int, title: str, started: str
) -> tuple[str, str]:
    text = TEXT[locale]
    key = entry.kind
    if key == "resume":
        key = "resume_hidden" if entry.hide_method_title else "resume"
    elif key == "learn" and not entry.worked_example_item_id:
        key = "learn_lesson"
    elif entry.hide_method_title and key not in ("mock", "sealed_mock", "error_review"):
        key = "mixed" if key != "review" else "review"
    label, reason = text[key]
    overdue = text["overdue"].format(days=entry.overdue_days) if entry.overdue_days else ""
    values = {
        "n": number,
        "title": title,
        "started": started,
        "minutes": entry.est_minutes,
        "overdue": overdue,
    }
    return label.format(**values), reason.format(**values)


def displaced_reason(entry: PlanEntry, raw: str, locale: str) -> str:
    return TEXT[locale]["displaced"] if entry.hide_method_title else raw


def set_text(kind: str, locale: str) -> tuple[str, str]:
    """Label and reason of a resume entry for an open mock (`mock`, `sealed`) or worksheet."""
    return TEXT[locale][f"resume_{kind}"]
