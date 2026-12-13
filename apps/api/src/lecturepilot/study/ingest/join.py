"""Join extracted tasks with their reference solutions into item drafts (deterministic)."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

from lecturepilot.study.ingest.records import FileCoverage, PageCoverage

_SPACE = re.compile(r"\s+")
_WORD = re.compile(r"\w+")


@dataclass
class Draft:
    id: str
    path: str
    digest: str
    origin: str  # past_exam | exercise_sheet
    label: str
    task: dict
    reference: str | None = None
    mcq_key: str | None = None
    numeric_answer: float | None = None
    step_order: list[str] | None = None
    answer_unit: str | None = None
    answer_expression: str | None = None
    family_id: str = ""
    warnings: list[str] = field(default_factory=list)

    @property
    def visible_text(self) -> str:
        parts = [self.task["stem"], *(s["stem"] for s in self.task["subparts"])]
        parts += [c["text"] for c in self.task["choices"]]
        return "\n".join(parts)


def item_id(digest: str, label: str, start_page: int) -> str:
    raw = f"{digest}\0{_SPACE.sub(' ', label.strip().lower())}\0{start_page}"
    return "it-" + hashlib.sha256(raw.encode()).hexdigest()[:16]


def drafts_from_tasks(path: str, digest: str, origin: str, windows: list[dict]) -> list[Draft]:
    drafts: dict[str, Draft] = {}
    for record in windows:
        for task in record["output"]["tasks"]:
            label = task["label"].strip()
            if label in drafts:
                drafts[label].warnings.append("duplicate task label in file; first kept")
                continue
            drafts[label] = Draft(
                id=item_id(digest, label, task["start_page"]),
                path=path,
                digest=digest,
                origin=origin,
                label=label,
                task=task,
            )
    return list(drafts.values())


def attach_solutions(drafts: list[Draft], windows: list[dict]) -> None:
    """Concatenate each label's solution parts in page order; keys and numbers from any part."""
    by_label = {d.label: d for d in drafts}
    parts: dict[str, list[tuple[int, dict]]] = {}
    for record in windows:
        for solution in record["output"]["solutions"]:
            parts.setdefault(solution["label"], []).append((solution["start_page"], solution))
    for label, pieces in parts.items():
        draft = by_label.get(label)
        if draft is None:
            continue
        pieces.sort(key=lambda piece: piece[0])
        draft.reference = "\n\n".join(p["reference"].strip() for _, p in pieces)
        draft.mcq_key = next((p["mcq_key"] for _, p in pieces if p["mcq_key"]), None)
        number = next((p["numeric_answer"] for _, p in pieces if p["numeric_answer"]), None)
        draft.numeric_answer = parse_number(number)
        draft.step_order = next((p["step_order"] for _, p in pieces if p.get("step_order")), None)
        draft.answer_unit = next(
            (p["answer_unit"] for _, p in pieces if p.get("answer_unit")), None
        )
        draft.answer_expression = next(
            (p["final_expression"] for _, p in pieces if p.get("final_expression")), None
        )


def parse_number(value: str | None) -> float | None:
    if value is None:
        return None
    cleaned = value.strip().replace("−", "-").replace(" ", "")
    if re.fullmatch(r"-?\d+,\d+", cleaned):
        cleaned = cleaned.replace(",", ".")
    try:
        number = float(cleaned)
    except ValueError:
        return None
    return number if number == number and abs(number) != float("inf") else None


def task_coverage(windows: list[dict], drafts: list[Draft], page_count: int) -> FileCoverage:
    ids = {d.label: d.id for d in drafts}
    return _coverage("items", windows, ids, page_count, spans=drafts)


def solution_coverage(windows: list[dict], drafts: list[Draft], page_count: int) -> FileCoverage:
    return _coverage("solutions", windows, {d.label: d.id for d in drafts}, page_count)


def _coverage(step, windows, ids, page_count, spans=()) -> FileCoverage:
    pages: dict[int, PageCoverage] = {}
    for record in windows:
        for entry in record["output"]["pages"]:
            found = [ids[label] for label in entry["labels"] if label in ids]
            reason = entry["no_item_reason"]
            if not found and entry["labels"] and not reason:
                reason = "continuation of a task listed on an earlier page"
            pages[entry["page"]] = PageCoverage(
                page=entry["page"], item_ids=found, no_item_reason=None if found else reason
            )
    for draft in spans:
        for page in range(draft.task["start_page"], draft.task["end_page"] + 1):
            entry = pages.get(page)
            if entry is not None and draft.id not in entry.item_ids:
                pages[page] = PageCoverage(page=page, item_ids=[*entry.item_ids, draft.id])
    return FileCoverage(step=step, pages=[pages[p] for p in sorted(pages)], pages_total=page_count)


def assign_families(drafts: list[Draft], threshold: float = 0.7) -> None:
    """Near-duplicate tasks (3-gram Jaccard over visible text) share one family."""
    parent = {d.id: d.id for d in drafts}

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    shingles = {d.id: _shingles(d.visible_text) for d in drafts}
    ordered = sorted(drafts, key=lambda d: d.id)
    for i, left in enumerate(ordered):
        for right in ordered[i + 1 :]:
            a, b = shingles[left.id], shingles[right.id]
            if a and b and len(a & b) / len(a | b) >= threshold:
                parent[find(right.id)] = find(left.id)
    groups: dict[str, list[str]] = {}
    for draft in drafts:
        groups.setdefault(find(draft.id), []).append(draft.id)
    for draft in drafts:
        draft.family_id = "fam-" + min(groups[find(draft.id)]).removeprefix("it-")


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = [w.lower() for w in _WORD.findall(text)]
    if len(words) < 8:
        return set()
    return {tuple(words[i : i + 3]) for i in range(len(words) - 2)}
