"""Prompt versions of every ingestion call; part of each artifact key and of revision.json."""

from lecturepilot.study.ingest.candidates import CANDIDATE_PROMPT
from lecturepilot.study.ingest.criteria import CRITERIA_PROMPT
from lecturepilot.study.ingest.criterion_tags import MAPPING_PROMPT
from lecturepilot.study.ingest.edges import EDGES_PROMPT
from lecturepilot.study.ingest.extract import EXTRACTOR_VERSION
from lecturepilot.study.ingest.ground import GROUND_PROMPT
from lecturepilot.study.ingest.gaps import CRITIC_PROMPT, GAP_PROMPT, REPAIR_PROMPT
from lecturepilot.study.ingest.merge import MERGE_PROMPT
from lecturepilot.study.ingest.roles import ROLE_PROMPT
from lecturepilot.study.ingest.solutions import SOLUTION_PROMPT
from lecturepilot.study.ingest.tagging import TAG_PROMPT
from lecturepilot.study.ingest.tasks import TASK_PROMPT

PROMPT_VERSIONS = {
    "extract": EXTRACTOR_VERSION,
    "role": ROLE_PROMPT,
    "tasks": TASK_PROMPT,
    "solutions": SOLUTION_PROMPT,
    "criteria": CRITERIA_PROMPT,
    "candidates": CANDIDATE_PROMPT,
    "merge": MERGE_PROMPT,
    "edges": EDGES_PROMPT,
    "tag": TAG_PROMPT,
    "criterion-tags": MAPPING_PROMPT,
    "ground": GROUND_PROMPT,
    "gaps": GAP_PROMPT,
    "gap-critic": CRITIC_PROMPT,
    "gap-repair": REPAIR_PROMPT,
}
