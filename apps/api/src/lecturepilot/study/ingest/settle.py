"""Turn manifests, role results and owner overrides into Material records plus a seal."""

from __future__ import annotations

from lecturepilot.study.ingest.records import Overrides, PageManifest, SealState
from lecturepilot.study.ingest.sealing import SealCandidate, decide_seal
from lecturepilot.study.knowledge import Material


def settle_materials(
    manifests: dict[str, PageManifest],
    roles: dict[str, dict | None],
    overrides: Overrides,
    previous: SealState,
) -> tuple[list[Material], SealState]:
    names = sorted(manifests)
    settled: dict[str, tuple[str, str | None, str, str | None]] = {}
    for name in names:
        found = roles.get(name)
        if name in overrides.roles:
            owner = overrides.roles[name]
            settled[name] = (
                owner.role,
                owner.pairs_with,
                "owner",
                (found or {}).get("detected_date"),
            )
        elif found is not None:
            settled[name] = (found["role"], found["pairs_with"], "model", found["detected_date"])
        else:
            settled[name] = ("other", None, "model", None)
    candidates = []
    for name in names:
        role, pairs, _, date = settled[name]
        pairs = pairs if pairs in manifests and pairs != name else None
        settled[name] = (role, pairs, settled[name][2], date)
        candidates.append(SealCandidate(name, role, pairs, date))
    seal = decide_seal(candidates, previous, overrides.seals)
    sealed = set(seal.sealed_paths)
    materials = []
    for name in names:
        manifest = manifests[name]
        role, pairs, source, _ = settled[name]
        materials.append(
            Material(
                path=name,
                digest=manifest.digest,
                kind=manifest.kind,
                role=role,
                role_source=source,
                pairs_with=pairs,
                sealed=name in sealed,
                page_count=manifest.page_count,
                pages_extracted=manifest.pages_extracted,
                status=manifest.status,
                error=manifest.error,
            )
        )
    return materials, seal
