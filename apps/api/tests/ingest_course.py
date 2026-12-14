"""A scripted course and a fake model that answers every ingestion step from prompt text.

Teaching pages state `CONCEPT: <title>. <sentence>`; task pages state `Exercise <n>: ...`;
solution pages state `Solution <n>: ...`. Sealed files carry distinctive markers.
"""

from __future__ import annotations

import re

from ingest_helpers import FakeModel, add_file, make_pdf

SEALED_EXAM_MARK = "SEALED-ZEBRA-7731"
SEALED_SOLUTION_MARK = "SEALED-QUOKKA-4410"
REFERENCE_MARK = "SECRET-REFERENCE-ALPHA"

ROLES = {
    "slides/lecture1.pdf": ("slides", None, None),
    "sheets/sheet1.pdf": ("exercise_sheet", None, None),
    "sheets/sheet1-solution.pdf": ("solution", "sheets/sheet1.pdf", None),
    "exams/exam-2022.pdf": ("past_exam", None, "2022-07"),
    "exams/exam-2023.pdf": ("past_exam", None, "2023-07"),
    "exams/exam-2023-solution.pdf": ("past_exam_solution", "exams/exam-2023.pdf", None),
    "sheets/sheet2.pdf": ("exercise_sheet", None, None),
    "slides/lecture2.pdf": ("slides", None, None),
}

FILES = {
    "slides/lecture1.pdf": [
        "Signals and Systems\nLecture 1",
        "CONCEPT: Fourier transform. The Fourier transform maps a signal x(t) to its spectrum X(f).",
        "CONCEPT: Convolution theorem. Convolution in time equals multiplication in frequency.",
    ],
    "sheets/sheet1.pdf": [
        "Exercise 1: Compute the Fourier transform of a rectangular pulse. (4 points)",
        "Exercise 2: Use the convolution theorem to find y = x * h. (6 points)",
    ],
    "sheets/sheet1-solution.pdf": [
        f"Solution 1: The spectrum is a sinc function {REFERENCE_MARK}.",
        "Solution 2: Multiply the spectra, then transform back.",
    ],
    "exams/exam-2022.pdf": [
        "Final exam 2022",
        "Exercise 1: State the Fourier transform of a Gaussian pulse. (10 points)",
    ],
    "exams/exam-2023.pdf": [
        f"Final exam 2023 {SEALED_EXAM_MARK}",
        f"Exercise 1: Prove the convolution theorem {SEALED_EXAM_MARK} variant. (10 points)",
    ],
    "exams/exam-2023-solution.pdf": [f"Solution 1: {SEALED_SOLUTION_MARK} full proof."],
}

SHEET2 = ["Exercise 1: Apply the Fourier transform to a decaying exponential. (5 points)"]


def write_course(layout, course_id, files=FILES) -> None:
    for path, pages in files.items():
        add_file(layout, course_id, path, make_pdf(pages))


def _pages(prompt: str) -> dict[int, str]:
    found = re.findall(r"=== page (\d+)[^=]*===\n(.*?)(?=\n\n=== page |\Z)", prompt, re.S)
    return {int(n): text for n, text in found}


def _owned(prompt: str) -> range:
    start, end = map(int, re.search(r"Owned pages: (\d+)-(\d+)", prompt).groups())
    return range(start, end + 1)


def role(request):
    path = re.search(r"File path: (.+)", request.prompt).group(1).strip()
    kind, pairs, date = ROLES.get(path, ("other", None, None))
    return {"role": kind, "pairs_with": pairs, "detected_date": date, "reason": "scripted"}


def tasks(request):
    pages, owned = _pages(request.prompt), _owned(request.prompt)
    found, coverage = [], []
    for page in owned:
        match = re.search(r"Exercise (\d+): (.*?)\s*\((\d+) points\)", pages.get(page, ""), re.S)
        if match:
            number, stem, points = match.groups()
            label = f"Exercise {number}"
            found.append(
                {
                    "label": label,
                    "stem": " ".join(stem.split()),
                    "subparts": [],
                    "choices": [],
                    "points": float(points),
                    "form": "free_response",
                    "start_page": page,
                    "end_page": page,
                    "est_minutes": 8,
                    "difficulty_hint": "medium",
                }
            )
            coverage.append({"page": page, "labels": [label], "no_item_reason": None})
        else:
            coverage.append({"page": page, "labels": [], "no_item_reason": "cover page"})
    return {"tasks": found, "pages": coverage}


def solutions(request):
    pages, owned = _pages(request.prompt), _owned(request.prompt)
    found, coverage = [], []
    for page in owned:
        match = re.search(r"Solution (\d+): (.*)", pages.get(page, ""), re.S)
        label = f"Exercise {match.group(1)}" if match else None
        if match and label in request.prompt.split("Task labels of the solved file:")[1]:
            found.append(
                {
                    "label": label,
                    "reference": " ".join(match.group(2).split()),
                    "mcq_key": None,
                    "numeric_answer": None,
                    "answer_unit": None,
                    "final_expression": None,
                    "step_order": None,
                    "start_page": page,
                }
            )
            coverage.append({"page": page, "labels": [label], "no_item_reason": None})
        else:
            coverage.append({"page": page, "labels": [], "no_item_reason": "blank page"})
    return {"solutions": found, "pages": coverage}


def criteria(request):
    total = re.search(r"Total points: ([\d.]+|not stated)", request.prompt).group(1)
    points = float(total) if total != "not stated" else 2.0
    return {
        "criteria": [
            {
                "text": "States the key idea",
                "points": points / 2,
                "check": "reasoning",
                "facet": "explain",
                "required": True,
            },
            {
                "text": "Carries out the computation",
                "points": points / 2,
                "check": "reasoning",
                "facet": "apply",
                "required": True,
            },
        ]
    }


def ground(request):
    """Rewrites the key idea in the course's own words when an excerpt defines it."""
    rules = re.findall(r"- \[([\d.]+) P, (\w+), (\w+), required=(\w+)\] (.+)", request.prompt)
    taught = re.search(r"CONCEPT: [^.]+\. ([^\n]+)", request.context)
    out, changes = [], []
    for points, check, facet, required, text in rules:
        if taught and text == "States the key idea":
            text = f"States the key idea as the course defines it: {taught.group(1)}"
            changes.append("course definition")
        out.append(
            {
                "text": text,
                "points": float(points),
                "check": check,
                "facet": facet,
                "required": required == "True",
            }
        )
    return {"criteria": out, "changes": changes}


def candidates(request):
    pages, owned = _pages(request.prompt), _owned(request.prompt)
    found, coverage = [], []
    for page in owned:
        text = " ".join(pages.get(page, "").split())
        match = re.search(r"CONCEPT: ([^.]+)\. (.*)", text)
        if match:
            title, sentence = match.groups()
            found.append(
                {
                    "title": title,
                    "summary": sentence,
                    "kind": "concept",
                    "emphasis": 2,
                    "anchors": [{"page": page, "quote": sentence}],
                }
            )
            coverage.append({"page": page, "labels": [title], "no_item_reason": None})
        else:
            coverage.append({"page": page, "labels": [], "no_item_reason": "title slide"})
    return {"candidates": found, "pages": coverage}


def merge(request):
    existing = dict(
        (t.lower(), i) for i, t in re.findall(r"- (c-[\w-]+): (.+?) —", request.context)
    )
    groups: dict[str, dict] = {}
    for cid, title in re.findall(r"- (cand-\w+): (.+?) \(", request.prompt):
        group = groups.setdefault(
            title.lower(),
            {
                "existing_id": existing.get(title.lower()),
                "title": title,
                "summary": f"About {title}",
                "kind": "concept",
                "candidate_ids": [],
            },
        )
        group["candidate_ids"].append(cid)
    return {"groups": list(groups.values())}


def _ids(context: str) -> dict[str, str]:
    return {title.lower(): cid for cid, title in re.findall(r"- (c-[\w-]+): (.+?) —", context)}


def edges(request):
    ids = _ids(request.context)
    targets = re.findall(r"c-[\w-]+", request.prompt.split("\n")[0])
    fourier, conv = ids.get("fourier transform"), ids.get("convolution theorem")
    requires = {conv: [fourier], fourier: [conv]} if fourier and conv else {}  # cycle on purpose
    return {
        "links": [
            {"concept_id": t, "requires": requires.get(t, []), "reason": "uses transforms"}
            for t in targets
        ],
        "confusables": [{"a_id": fourier, "b_id": conv, "reason": "both frequency domain"}]
        if fourier in targets and conv
        else [],
    }


def tag(request):
    ids = _ids(request.context)
    result = []
    for ref, text in re.findall(r"\[(it-[\w-]+)\]\n(.*?)(?=\n\n\[it-|\Z)", request.prompt, re.S):
        hits = [cid for title, cid in ids.items() if title in text.lower()]
        result.append({"item_ref": ref, "concept_ids": hits[:3] or [next(iter(ids.values()))]})
    return {"tags": result}


def gap_item(slot: str) -> dict:
    return {
        "form": "explain" if slot != "applied" else "free_response",
        "stem": f"Explain the idea ({slot}).",
        "choices": [],
        "mcq_key": None,
        "option_explanations": [],
        "numeric_answer": None,
        "reference": "GENERATED-REFERENCE",
        "criteria": [{"text": "Idea", "points": 2.0, "check": "reasoning", "facet": "explain"}],
        "points": 2.0,
        "est_minutes": 3,
        "difficulty_hint": "easy",
        "excerpt_ids": ["E1"],
    }


def gaps(request):
    slots = re.findall(r"\d+\. (\w+)", request.prompt.split("Slots:")[-1])
    return {"items": [gap_item(s) for s in slots]}


def critic(request):
    count = len(re.findall(r"^\[\d+\]", request.prompt, re.M))
    return {
        "verdicts": [
            {"index": n, "ok": True, "category": "none", "detail": ""} for n in range(count)
        ]
    }


def repair(request):
    slots = request.prompt.split("Slots:")[-1].strip().split(", ")
    return {"items": [gap_item(s) for s in slots]}


HANDLERS = {
    "role": role,
    "tasks": tasks,
    "solutions": solutions,
    "criteria": criteria,
    "candidates": candidates,
    "merge": merge,
    "edges": edges,
    "tag": tag,
    "ground": ground,
    "gaps": gaps,
    "gap-critic": critic,
    "gap-repair": repair,
}
HANDLERS |= {f"sealed-{step}": HANDLERS[step] for step in ("tasks", "solutions", "criteria", "tag")}


def fake_model(**kwargs) -> FakeModel:
    return FakeModel(dict(HANDLERS), **kwargs)
