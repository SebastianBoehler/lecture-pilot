"""The learner's committed answer as plain text for a model prompt (tutor, correction).

It is private to one learner, so callers place it after the cache boundary. Every field the
learner gave is included: typed text, the chosen option, the number, the step order (as the
step texts) and the number of photos; an answer that only exists on paper says so.
"""

from __future__ import annotations

from lecturepilot.study.items import Item
from lecturepilot.study_api.attempt_models import AnswerView
from lecturepilot.study_api.item_wire import step_id

UNSEEN = "(written on paper; no photo was uploaded)"


def describe_answer(item: Item, attempt_id: str, answer: AnswerView | None) -> str:
    if answer is None:
        return "(no answer)"
    if answer.could_not_start:
        return "(the learner could not start)"
    lines = []
    if answer.choice:
        text = next((c.text for c in item.choices if c.id == answer.choice), "")
        lines.append(f"Chosen option: {answer.choice}" + (f" ({text})" if text else ""))
    if answer.numeric:
        lines.append(f"Numeric answer: {answer.numeric}")
    if answer.ordering:
        steps = {step_id(attempt_id, s.label): s for s in item.subparts}
        ordered = [steps[sid] for sid in answer.ordering if sid in steps]
        lines.append("Steps in the learner's order:")
        lines += [f"{n}. ({s.label}) {s.stem}" for n, s in enumerate(ordered, 1)]
    if answer.markdown.strip():
        lines += ["Typed answer:", answer.markdown.strip()]
    if answer.images:
        lines.append(f"Handwritten work: {len(answer.images)} photo(s) attached.")
    return "\n".join(lines) or UNSEEN
