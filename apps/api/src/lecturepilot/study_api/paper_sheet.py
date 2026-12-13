"""Paper sheets of a mock or worksheet: a question sheet with writing space and a separate
solution sheet (reference, keys and the criteria checklist with points), as LaTeX for the
bounded TeX worker and as a print-optimised HTML view (the second renderer).

Inputs are trusted only after escaping: text goes through `render_exam_markup` (allow-listed
math) for TeX and `html.escape` for HTML, where math stays as its LaTeX source.
"""

from __future__ import annotations

import html
from dataclasses import dataclass

from lecturepilot.exams.practice_exam_latex import escape_tex, render_exam_markup
from lecturepilot.study.items import Item
from lecturepilot.study_api.item_wire import canonical_steps, has_steps, max_points, printed_steps

LABELS = {
    "en": {
        "question": "Question",
        "points": "points",
        "minutes": "minutes",
        "solutions": "Solutions",
        "criteria": "Criteria",
        "answer": "Correct answer",
        "order": "Write the steps in the right order (numbers):",
        "order_solution": "Order",
        "examples": "Worked examples: study these first",
        "solution": "Solution",
        "name": "Name, date",
        "no_solution": "No reference solution is available: mark this answer with the "
        "criteria only.",
    },
    "de": {
        "question": "Aufgabe",
        "points": "Punkte",
        "minutes": "Minuten",
        "solutions": "Lösungen",
        "criteria": "Bewertungskriterien",
        "answer": "Richtige Antwort",
        "order": "Schreibe die Schritte in der richtigen Reihenfolge auf (Nummern):",
        "order_solution": "Reihenfolge",
        "examples": "Lösungsbeispiele: zuerst durcharbeiten",
        "solution": "Lösung",
        "name": "Name, Datum",
        "no_solution": "Keine Musterlösung vorhanden: bewerte diese Antwort nur anhand der "
        "Kriterien.",
    },
}


@dataclass(frozen=True)
class SheetEntry:
    number: int
    item: Item
    attempt_id: str
    variant: str


@dataclass(frozen=True)
class Sheet:
    title: str
    language: str
    minutes: int | None
    entries: list[SheetEntry]
    worked_examples: list[Item]


def _steps(entry: SheetEntry) -> list[tuple[int, str, str]]:
    """(printed number, step id, text) in the attempt's shuffled order."""
    return [(n, sid, text) for n, sid, _, text in printed_steps(entry.item, entry.attempt_id)]


def _solution_lines(entry: SheetEntry, t: dict) -> list[tuple[str, str]]:
    """(kind, text) pairs; kind is `label` or `text`."""
    item, private = entry.item, entry.item.private
    out: list[tuple[str, str]] = []
    if item.form == "mcq" and private.mcq_key:
        choice = next((c for c in item.choices if c.id == private.mcq_key), None)
        out.append(
            ("label", f"{t['answer']}: {private.mcq_key}" + (f" ({choice.text})" if choice else ""))
        )
    if private.numeric_answer is not None:
        tolerance = f" ± {private.tolerance:g}" if private.tolerance else ""
        out.append(("label", f"{t['answer']}: {private.numeric_answer:g}{tolerance}"))
    if has_steps(item):
        printed = {sid: n for n, sid, _ in _steps(entry)}
        order = ", ".join(str(printed[sid]) for sid in canonical_steps(item, entry.attempt_id))
        out.append(("label", f"{t['order_solution']}: {order}"))
    if text := (private.worked_solution or private.reference or "").strip():
        out.append(("text", text))
    if not any(kind == "text" for kind, _ in out) and not (
        private.mcq_key or private.numeric_answer is not None or has_steps(item)
    ):
        out.append(("label", t["no_solution"]))  # said explicitly, never a silent checklist
    return out


def tex_source(sheet: Sheet, *, solutions: bool, markup: bool = True) -> str:
    t = LABELS[sheet.language]
    render = render_exam_markup if markup else escape_tex
    head = f"{sheet.title} --- {t['solutions']}" if solutions else sheet.title
    lines = [
        r"\documentclass[11pt,a4paper]{article}",
        r"\usepackage[margin=2.2cm]{geometry}",
        r"\usepackage{amsmath}",
        r"\usepackage{amssymb}",
        r"\setlength{\parindent}{0pt}",
        r"\begin{document}",
        rf"\section*{{{escape_tex(head)}}}",
    ]
    if sheet.minutes and not solutions:
        lines.append(
            rf"{sheet.minutes} {t['minutes']}\hfill {escape_tex(t['name'])}: \rule{{6cm}}{{0.4pt}}\par"
        )
    if sheet.worked_examples and not solutions:
        lines.append(rf"\subsection*{{{escape_tex(t['examples'])}}}")
        for example in sheet.worked_examples:
            body = example.private.worked_solution or example.private.reference or ""
            lines += [
                render(example.stem) + r"\par",
                rf"\textbf{{{t['solution']}:}} " + render(body) + r"\par\vspace{1em}",
            ]
    for entry in sheet.entries:
        item = entry.item
        points = max_points(item)
        lines += [
            r"\vspace{1em}\goodbreak",  # long questions may break across pages
            rf"\subsection*{{{t['question']} {entry.number} \hfill {points:g} {t['points']}}}",
            render(item.stem) + r"\par",
        ]
        if not has_steps(item):
            lines += [
                rf"\textbf{{({escape_tex(s.label)})}} " + render(s.stem) + r"\par"
                for s in item.subparts
            ]
        if item.form == "mcq" and entry.variant == "standard":
            lines += [
                rf"$\square$\quad \textbf{{{escape_tex(c.id)}}} " + render(c.text) + r"\par"
                for c in item.choices
            ]
        if has_steps(item):
            lines += [rf"({n}) " + render(text) + r"\par" for n, _, text in _steps(entry)]
            if not solutions:
                lines.append(escape_tex(t["order"]) + r"\par")
        if solutions:
            for kind, text in _solution_lines(entry, t):
                lines.append(
                    (rf"\textbf{{{escape_tex(text)}}}" if kind == "label" else render(text))
                    + r"\par"
                )
            lines.append(rf"\textbf{{{t['criteria']}:}}\par")
            lines += [
                rf"$\square$\quad ({c.points:g}) " + render(c.text) + r"\par"
                for c in item.private.criteria
            ]
        else:
            space = min(12.0, max(3.0, item.est_minutes * 0.6))
            lines.append(rf"\vspace{{{space:.1f}cm}}")
        lines.append(r"\par")
    lines += [r"\end{document}", ""]
    return "\n".join(lines)


def html_source(sheet: Sheet, *, solutions: bool) -> str:
    t, e = LABELS[sheet.language], html.escape
    head = f"{sheet.title} — {t['solutions']}" if solutions else sheet.title
    parts = [
        "<!doctype html><html><head><meta charset='utf-8'><title>", e(head), "</title><style>",
        "body{font:12pt/1.45 Georgia,serif;max-width:46rem;margin:2rem auto;color:#111}",
        "h1{font-size:1.4rem}h2{font-size:1.1rem;margin-top:1.6rem}h2{break-after:avoid}",
        ".space{border-bottom:1px solid #999}.pts{float:right;font-weight:normal}",
        "p{white-space:pre-wrap}@media print{body{margin:0}}",
        "</style></head><body><h1>", e(head), "</h1>",
    ]  # fmt: skip
    if sheet.minutes and not solutions:
        parts.append(f"<p>{sheet.minutes} {e(t['minutes'])}</p>")
    if sheet.worked_examples and not solutions:
        parts.append(f"<h2>{e(t['examples'])}</h2>")
        for example in sheet.worked_examples:
            body = example.private.worked_solution or example.private.reference or ""
            parts.append(f"<p>{e(example.stem)}</p><p><b>{e(t['solution'])}:</b> {e(body)}</p>")
    for entry in sheet.entries:
        item = entry.item
        parts.append(
            f"<section><h2>{e(t['question'])} {entry.number}"
            f"<span class='pts'>{max_points(item):g} {e(t['points'])}</span></h2>"
            f"<p>{e(item.stem)}</p>"
        )
        if not has_steps(item):
            parts += [f"<p><b>({e(s.label)})</b> {e(s.stem)}</p>" for s in item.subparts]
        if item.form == "mcq" and entry.variant == "standard":
            parts += [f"<p>☐ <b>{e(c.id)}</b> {e(c.text)}</p>" for c in item.choices]
        if has_steps(item):
            parts += [f"<p>({n}) {e(text)}</p>" for n, _, text in _steps(entry)]
            if not solutions:
                parts.append(f"<p>{e(t['order'])}</p>")
        if solutions:
            for kind, text in _solution_lines(entry, t):
                parts.append(f"<p><b>{e(text)}</b></p>" if kind == "label" else f"<p>{e(text)}</p>")
            parts.append(f"<p><b>{e(t['criteria'])}:</b></p>")
            parts += [f"<p>☐ ({c.points:g}) {e(c.text)}</p>" for c in item.private.criteria]
        else:
            height = min(18, max(4, int(item.est_minutes * 0.9)))
            parts.append(f"<div class='space' style='height:{height}rem'></div>")
        parts.append("</section>")
    parts.append("</body></html>")
    return "".join(parts)
