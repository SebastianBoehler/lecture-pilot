"""Deterministic pieces: DAG validation, anchors, windows, families and weights."""

import asyncio

import pytest

from lecturepilot.llm.model_client import ModelExecutionError
from lecturepilot.study.ingest.anchors import quote_on_page
from lecturepilot.study.ingest.edges import EDGE_BATCH, build_dag, confusable_pairs, propose_edges
from lecturepilot.study.ingest.records import StepStatus
from lecturepilot.study.ingest.join import Draft, assign_families, parse_number
from lecturepilot.study.ingest.weights import WeightItem, exam_weights
from lecturepilot.study.ingest.windows import page_windows


def test_dag_accepts_in_order_and_quarantines_cycle_closing_edges():
    graph, rejected = build_dag(
        ["a", "b", "c"],
        [("b", "a"), ("c", "b"), ("a", "c"), ("a", "a"), ("b", "a"), ("x", "a")],
    )
    assert graph == {"a": [], "b": ["a"], "c": ["b"]}
    reasons = [r["reason"] for r in rejected]
    assert reasons[0] == "would close cycle: a -> c -> b -> a"
    assert reasons[1:] == ["self prerequisite", "duplicate edge", "unknown concept id"]


def test_confusables_are_symmetric_and_deduplicated():
    pairs = confusable_pairs(["a", "b"], [("b", "a"), ("a", "b"), ("a", "a"), ("a", "z")])
    assert pairs == {"a": ["b"], "b": []}


def test_anchor_quotes_match_fuzzily_but_not_elsewhere():
    page = "The  Fourier transform maps a signal x(t)\nto its spectrum X(f), see Fig. 2."
    assert quote_on_page("Fourier transform maps a signal x(t) to its spectrum", page)
    assert quote_on_page("the fourier transfom maps a signal x(t) to its spectrum", page)
    assert not quote_on_page("Laplace transform maps a system to its poles and zeros", page)
    assert not quote_on_page("Fourier", page)
    assert quote_on_page("x = 2", "Let x = 2 here.")
    assert not quote_on_page("x = 2", "x = 7. See also figure 2.")  # short formulas stay strict
    assert not quote_on_page("any quote here", "")


def test_quotes_match_pages_whose_math_letters_are_doubled_unicode():
    # Some PDF text layers emit each math glyph twice as a Mathematical Alphanumeric Symbol.
    page = "•   \U0001d434\U0001d434(\U0001d461\U0001d461) = \U0001d443\U0001d443(\U0001d434\U0001d434≤\U0001d461\U0001d461)   (Verteilungsfunktion)"
    assert quote_on_page("A(t) = P(A≤t) (Verteilungsfunktion)", page)
    assert quote_on_page("A(∞) = 1", "o  \U0001d434\U0001d434(∞) = 1")


def test_quotes_match_reordered_formulas_and_set_off_subscripts():
    page = "Varianz\nVAR[A] = µ 2 = E[(A − m 1 ) 2 ]\n= m 2 − m 1 2  (zweites zentrales Moment)"
    assert quote_on_page("VAR[A] = µ2 = E[(A - m1)2] = m2 - m1 2", page)
    scattered = "1 − α / 2   1 − α / 2\np̂ − z ; p̂ + z\nist das approximative Konfidenzintervall"
    assert quote_on_page(
        "p̂ − z1−α/2 ; p̂ + z1−α/2 ist das approximative Konfidenzintervall", scattered
    )
    assert not quote_on_page("Die Korrelation ist die normierte Kovarianz.", page)
    # Prose keeps a same-length window: scattered words of another sentence do not match.
    prose = "The expected runtime is linear. Set the initial value to zero."
    assert not quote_on_page("The expected value is zero", prose)


def test_windows_cover_every_page_once_and_never_split_large_pages():
    sizes = [100] * 9 + [90_000] + [100] * 3
    windows = page_windows(sizes, 4)
    owned = [p for w in windows for p in w.owned]
    assert owned == list(range(1, 14))
    assert any(list(w.owned) == [10] for w in windows)
    assert windows[0].before == 0 and windows[-1].after == 0


def _draft(n, text, path="a.pdf"):
    task = {"stem": text, "subparts": [], "choices": []}
    return Draft(id=f"it-{n}", path=path, digest="d", origin="exercise_sheet", label=n, task=task)


def test_near_duplicate_tasks_share_a_family():
    text = "Compute the Fourier transform of the rectangular pulse of width T and height A"
    drafts = [
        _draft("1", text),
        _draft("2", text + " carefully", path="b.pdf"),
        _draft("3", "Prove that convolution in time equals multiplication in the frequency domain"),
    ]
    assign_families(drafts)
    assert drafts[0].family_id == drafts[1].family_id != drafts[2].family_id


def test_numbers_parse_strictly():
    assert parse_number("0,25") == 0.25 and parse_number("−3") == -3.0
    assert parse_number("about 3") is None and parse_number("nan") is None


def test_weights_prefer_past_exam_points_normalised_per_paper():
    items = [
        WeightItem("past_exam", "p1", 30.0, ("a",)),
        WeightItem("past_exam", "p1", 10.0, ("b",)),
        WeightItem("past_exam", "p2", 5.0, ("a",)),
        WeightItem("exercise_sheet", "s1", None, ("c",)),
    ]
    weights = exam_weights(["a", "b", "c", "d", "e"], items, {"d": 3.0})
    assert weights["a"] == (0.875, "past_exam_points")
    assert weights["b"] == (0.125, "past_exam_points")
    assert weights["c"] == (0.5, "exercise_frequency")
    assert weights["d"] == (0.25, "source_emphasis")
    assert weights["e"] == (0.02, "unknown")


class _Runner:
    """Answers each edges batch from `links`; raises for a batch holding `broken`."""

    def __init__(self, links: dict[str, list[str]], broken: str | None = None) -> None:
        self.links, self.broken, self.meter = links, broken, StepStatus()
        self.prompts: list[str] = []

    def step(self, name: str) -> StepStatus:
        return self.meter

    async def call(self, request, key):
        self.prompts.append(request.prompt)
        targets = request.prompt.split("\n")[0].removeprefix("Targets: ").split(", ")
        if self.broken in targets:
            raise ModelExecutionError("provider down")
        with pytest.raises(ValueError, match="one links entry per target"):
            request.validate({"links": [], "confusables": []})  # coverage is enforced
        out = {
            "links": [
                {"concept_id": t, "requires": self.links.get(t, []), "reason": "r"} for t in targets
            ],
            "confusables": [],
        }
        return {"output": request.validate(out)}


def _listing(n: int) -> list[dict]:
    return [
        {"id": f"c{i}", "title": f"T{i}", "summary": "s", "where": f"K.pdf p.{i}"} for i in range(n)
    ]


def test_edges_ask_about_every_concept_in_batches_and_prefer_backward_edges() -> None:
    runner = _Runner({"c1": ["c2", "c0"], "c45": ["c3"]})
    out = asyncio.run(propose_edges(runner, _listing(EDGE_BATCH + 10)))
    assert len(runner.prompts) == 2
    pairs = [(e["concept_id"], e["requires_id"]) for e in out["prerequisites"]]
    assert pairs == [("c1", "c0"), ("c45", "c3"), ("c1", "c2")]  # forward edge last


def test_a_failed_edges_batch_is_retried_in_halves_and_recorded() -> None:
    runner = _Runner({"c45": ["c3"], "c1": ["c0"]}, broken="c0")
    out = asyncio.run(propose_edges(runner, _listing(EDGE_BATCH + 10)))
    pairs = [(e["concept_id"], e["requires_id"]) for e in out["prerequisites"]]
    assert pairs == [("c1", "c0"), ("c45", "c3")]  # only c0's own answer is lost
    assert len(runner.meter.errors) == 1 and "c0" in runner.meter.errors[0]
    with pytest.raises(ModelExecutionError):
        asyncio.run(propose_edges(_Runner({}, broken="c0"), _listing(1)))


def test_grounded_criteria_reject_garbled_pdf_symbols() -> None:
    from lecturepilot.study.ingest.ground import GroundedOut, _no_glyphs

    def out(text: str) -> GroundedOut:
        criterion = {"text": text, "points": 1, "check": "reasoning", "facet": "recall"}
        return GroundedOut.model_validate(
            {"criteria": [{**criterion, "required": True}], "changes": []}
        )

    with pytest.raises(ValueError, match="garbled PDF symbol"):
        _no_glyphs(None)(out("Definiert den Ereignisraum als a9 = {...}"))
    _no_glyphs(None)(out(r"Definiert den Ereignisraum als \(\Omega\); Code `ax.plot(x, y1)`"))
