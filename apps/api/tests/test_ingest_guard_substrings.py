"""Seal guards compare by substring in both directions, so a short line shared as part of a
longer line (course title inside a protocol header) never blocks a legitimate call."""

import pytest

from lecturepilot.study.ingest.calls import SealedLeak
from lecturepilot.study.ingest.model_client import ModelRequest
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import PageManifest
from lecturepilot.study.ingest.seal_guard import SealGuard
from lecturepilot.study.ingest.sealed_extraction import IsolationGuard

from ingest_helpers import make_course

SEALED = "Natural Language Processing Exam Protocol 2025\nQ1 derive the Viterbi recursion fully"
OPEN = "Natural Language Processing\nHidden Markov models assume a first-order chain"


def _manifests(tmp_path):
    layout, course_id = make_course(tmp_path)
    paths = KnowledgePaths(layout, course_id)
    manifests = []
    for digest, text in (("a" * 64, SEALED), ("b" * 64, OPEN)):
        paths.pages(digest).mkdir(parents=True)
        paths.page_text(digest, 1).write_text(text)
        manifests.append(
            PageManifest(
                extractor_version="x",
                path=digest,
                digest=digest,
                kind="pdf",
                page_count=1,
                pages_extracted=1,
                images=False,
                status="ready",
            )
        )
    return paths, manifests


def _request(prompt: str) -> ModelRequest:
    return ModelRequest(step="tasks", instructions="", context="", prompt=prompt, schema={})


def test_isolation_guard_allows_the_sealed_paper_containing_a_shared_title(tmp_path):
    paths, (sealed, open_) = _manifests(tmp_path)
    guard = IsolationGuard(paths, [sealed], [open_])
    guard(_request(SEALED))  # the sealed paper's own text must pass
    with pytest.raises(SealedLeak):
        guard(_request(SEALED + "\nHidden Markov models assume a first-order chain"))


def test_seal_guard_ignores_sealed_lines_contained_in_open_text(tmp_path):
    paths, (sealed, open_) = _manifests(tmp_path)
    open_superset = "Natural Language Processing Exam Protocol 2025 — public cover sheet"
    paths.page_text(open_.digest, 1).write_text(OPEN + "\n" + open_superset)
    guard = SealGuard(paths, [sealed], [open_])
    guard(_request(open_superset))  # the shared header occurs in open material
    with pytest.raises(SealedLeak):
        guard(_request("Q1 derive the Viterbi recursion fully"))
