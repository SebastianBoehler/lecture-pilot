"""Learner-visible views of the knowledge image. Private item data and sealed material never
appear here: items are allow-list `ItemPublicView`s, sealed files expose no coverage or pages,
and solution files expose no page text or model-written page notes."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from lecturepilot.study.ingest.page_store import read_page_text
from lecturepilot.study.ingest.paths import KnowledgePaths
from lecturepilot.study.ingest.records import FileCoverage, MaterialsFile, PageCoverage, SealState
from lecturepilot.study.knowledge import Concept, KnowledgeSnapshot, Material
from lecturepilot.study.items import ItemPublicView

PRIVATE_ROLES = {"solution", "past_exam_solution"}
VISIBLE_STATUSES = {"active", "flagged"}


class PublicMaterial(BaseModel):
    model_config = ConfigDict(extra="forbid")

    material: Material
    coverage: list[FileCoverage]


class PublicKnowledge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    course_id: str
    revision: str | None
    seal: SealState
    seal_decision_pending: bool
    materials: list[PublicMaterial]
    concepts: list[Concept]
    items: list[ItemPublicView]


class HiddenMaterial(PermissionError):
    pass


def public_knowledge(
    course_id: str, snapshot: KnowledgeSnapshot | None, materials: MaterialsFile
) -> PublicKnowledge:
    return PublicKnowledge(
        course_id=course_id,
        revision=snapshot.revision if snapshot else None,
        seal=materials.seal,
        seal_decision_pending=materials.seal.seal_decision_pending,
        materials=[
            PublicMaterial(material=m, coverage=_coverage(m, materials.coverage.get(m.path, [])))
            for m in materials.materials
        ],
        concepts=list(snapshot.concepts) if snapshot else [],
        items=[
            item.public_view()
            for item in (snapshot.items if snapshot else [])
            if item.status in VISIBLE_STATUSES
        ],
    )


def visible_page_text(
    paths: KnowledgePaths, materials: MaterialsFile, digest: str, page: int
) -> str:
    """Page text for lessons, search and tutor tools; refuses sealed and solution files."""
    owners = [m for m in materials.materials if m.digest == digest]
    if not owners:
        raise HiddenMaterial("Unknown material.")
    if any(m.sealed or m.role in PRIVATE_ROLES for m in owners):
        raise HiddenMaterial("This material is sealed or holds reference solutions.")
    if not 1 <= page <= min(m.pages_extracted for m in owners):
        raise HiddenMaterial("Page out of range.")
    return read_page_text(paths, digest, page)


def _coverage(material: Material, coverage: list[FileCoverage]) -> list[FileCoverage]:
    if material.sealed:
        return []
    if material.role not in PRIVATE_ROLES:
        return coverage
    return [
        FileCoverage(
            step=c.step,
            pages_total=c.pages_total,
            pages=[
                PageCoverage(
                    page=p.page,
                    item_ids=p.item_ids,
                    no_item_reason=None if p.item_ids else "no item",
                )
                for p in c.pages
            ],
        )
        for c in coverage
    ]
