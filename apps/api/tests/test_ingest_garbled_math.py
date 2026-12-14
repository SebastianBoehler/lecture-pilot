"""Garbled math in model output (control characters, doubled backslashes) never reaches items.

The failure shapes are the ones found in a real course: a JSON escape ate a LaTeX command's
backslash (`\\f` of `\\frac` became U+000C, `\\b` of `\\beta` U+0008, `\\t` of `\\to` a tab),
a stray U+0005 replaced the backslash of `\\Omega`, and over-escaped JSON left `\\\\cap`.
"""

import json

import pytest

from lecturepilot.study.ingest.assemble_items import generated_item
from lecturepilot.study.ingest.calls import parser
from lecturepilot.study.ingest.criteria import CriteriaOut, check_criteria
from lecturepilot.study.ingest.gap_checks import check_gap_item
from lecturepilot.study.ingest.notation import check_texts, garbled
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.service import IngestionService

from ingest_course import fake_model, gap_item, write_course
from ingest_helpers import make_course

BROKEN = {
    "stray U+0005 before Omega": ("Formulieren Sie den Ereignisraum $\x05Omega$.", "U+0005"),
    "\\f of \\frac": ("Es gilt $p = \x0crac{k}{n}$.", "U+000C"),
    "\\b of \\beta": ("Der Parameter $\x08eta$ ist positiv.", "U+0008"),
    "\\t of \\to": ("Es gilt \\(\\lim_{x\to\\infty}F_X(x)=1\\).", "U+0009"),
    "ANSI bold": ("Anteil \x1b[1mp = k/n\x1b[0m geschätzt.", "U+001B"),
    "doubled \\cap": ("Definiert \\\\(A \\\\cap B\\\\) als Schnitt.", "\\\\("),
    "doubled \\cup only": ("Gibt \\(P(A \\\\cup B)\\) an.", "\\\\cup"),
    "doubled \\ldots": ("Folge \\(X_0,X_1,\\\\ldots\\).", "\\\\ldots"),
}


@pytest.mark.parametrize("text,needle", BROKEN.values(), ids=BROKEN.keys())
def test_garbled_names_the_damage_and_how_to_write_latex(text, needle):
    finding = garbled(text)
    assert finding is not None and needle in finding
    assert "one backslash" in finding and "\\frac" in finding and "\\Omega" in finding


def test_clean_multi_line_latex_passes():
    clean = (
        "Gegeben ist\n$$X=\\begin{pmatrix}1\\\\\\vdots\\\\1\\end{pmatrix}$$\nund\n"
        "\\[\nf(x,y)=\\begin{cases}1,&y=1,\\\\x,&y=0.\\end{cases}\n\\]\n"
        "Tabelle: $a & b\\\\\\hline c & d$, Zeilenumbruch \\\\[2pt] und Pfad C:\\Users.\n"
        "def f():\n\treturn 1\r\n"
    )
    assert garbled(clean) is None
    check_texts({"items": [{"stem": clean, "choices": [{"text": "$\\Omega$"}]}]})


def test_check_texts_points_at_the_field():
    with pytest.raises(ValueError, match=r"items\[0\]\.stem: .*U\+0005"):
        check_texts({"items": [{"stem": "$\x05Omega$", "points": 1.0}]})


def _criteria(text: str) -> dict:
    one = {"text": text, "points": 1.0, "check": "reasoning", "facet": "recall"}
    return {"criteria": [{**one, "required": True}]}


def test_every_step_validator_rejects_garbled_text_but_a_stale_result_may_pass():
    broken = _criteria("Gibt \\(P(A \\\\cup B)\\) an.")
    with pytest.raises(ValueError, match="one backslash"):
        parser(CriteriaOut, check_criteria(None))(broken)
    lenient = parser(CriteriaOut, check_criteria(None, notation=False), text=False)
    assert lenient(broken)["criteria"][0]["text"] == "Gibt \\(P(A \\\\cup B)\\) an."


def test_a_garbled_gap_item_is_flagged_and_never_built():
    item = {**gap_item("applied"), "stem": "Formulieren Sie $\x05Omega$."}
    problems = check_gap_item(item, {"E1"})
    assert len(problems) == 1 and "one backslash" in problems[0]
    assert "Formulieren" not in problems[0]  # hidden reasons stay content-free
    built = generated_item("it-g-1", "c-1", item, {"E1": ["d" * 64, 1]})
    assert built == "garbled notation"


async def _ingest(layout, course_id, model):
    service = IngestionService(layout, lambda: model)
    await service.start_ingestion(course_id)
    status = await service.wait(course_id)
    assert status.state == "succeeded", status.error
    return service, status


def _corrupt(paths: KnowledgePaths, step: str, edit) -> None:
    for path in sorted((paths.ingest_dir / "artifacts" / step).glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if edit(record["output"]):
            path.write_text(json.dumps(record), encoding="utf-8")
            return
    raise AssertionError(f"no {step} artifact to corrupt")


def _first_task(output: dict) -> bool:
    if not output["tasks"]:
        return False
    output["tasks"][0]["stem"] = "Wie wirkt sich bei $GI/D/1-\x00\\infty$ das aus?"
    return True


def _first_criterion(output: dict) -> bool:
    output["criteria"][0]["text"] = "Gibt \\\\(P(A \\\\cap B)\\\\) an."
    return True


def _first_gap(output: dict) -> bool:
    output["items"][0]["stem"] = "Formulieren Sie den Ereignisraum $\x05Omega$."
    return True


async def test_reingest_redoes_only_garbled_artifacts_and_publishes_clean_items(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("LECTUREPILOT_BOUNDED_PROCESSING", "0")
    layout, course_id = make_course(tmp_path)
    write_course(layout, course_id)
    await _ingest(layout, course_id, fake_model())
    paths = KnowledgePaths(layout, course_id)
    _corrupt(paths, "tasks", _first_task)
    _corrupt(paths, "criteria", _first_criterion)
    _corrupt(paths, "gaps", _first_gap)

    model = fake_model()
    service, _ = await _ingest(layout, course_id, model)
    steps = model.steps()
    assert steps.count("tasks") == 1 and steps.count("gap-repair") == 1
    assert "criteria" in steps
    assert not {"role", "candidates", "merge", "edges", "gaps"} & set(steps)
    snapshot = await service.knowledge_snapshot(course_id)
    for item in snapshot.items:
        check_texts(item.model_dump(mode="json"))

    again = fake_model()
    await _ingest(layout, course_id, again)
    assert again.requests == []  # the redone artifacts are clean and stay cached
