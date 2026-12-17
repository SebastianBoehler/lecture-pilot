"""Per-course planning context: indices over knowledge and state, item freshness, weights and
time estimates. Built once per `plan` call; read-only afterwards."""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from statistics import median

from lecturepilot.study.course_order import material_ranks, position, teaching_order
from lecturepilot.study.items import Item
from lecturepilot.study.learner_state import (
    EVIDENCE_VALUE,
    WEAK_STATES,
    AttemptRecord,
)
from lecturepilot.study.plan_calendar import CourseCalendar
from lecturepilot.study.plan_models import CoursePlanInput
from lecturepilot.study.plan_pace import Pace, correction_minutes, finish_pace, work_minutes
from lecturepilot.study.workflow import workflow_stage


LESSON_MINUTES = 8
RETENTION_HORIZON_DAYS = 30  # keep mastered material at least this long (no exam date)
HISTORY_DAYS = 7  # recent committed work that breaks daily queue ties
QUEUE_OF_MODE = {
    "review": "due",
    "new": "new",
    "probe": "new",
    "placement": "new",
    "mixed": "mixed",
}
READY_STATES = frozenset({"supported", "independent_once", "demonstrated_after_delay"})
# Attempts that come with or after teaching (a worked example or lesson first, or a review of
# acquired work). Placement and prerequisite probes, mocks and worksheet items planned as
# such teach nothing: their topic leaves acquisition only by a test-out.
TAUGHT_MODES = frozenset({"new", "lesson", "review", "mixed"})
SECURE_STATES = frozenset({"independent_once", "demonstrated_after_delay"})
# The learner's relevance call scales a concept's exam weight (heuristic factors).
RELEVANCE_FACTOR = {"core": 3.0, "normal": 1.0, "unlikely": 0.25, "skip": 0.0}


class CourseContext:
    def __init__(
        self,
        data: CoursePlanInput,
        cal: CourseCalendar,
        pace: Pace | None = None,
    ) -> None:
        self.data = data
        self.pace = pace or Pace()
        self.daily_minutes = 0  # the course's time available, set by `allocate`
        self.course = data.course
        self.knowledge = data.knowledge
        self.state = data.state
        self.cal = cal
        self.course_id = data.course.id
        self.items = {i.id: i for i in data.knowledge.items}
        self.concepts = {c.id: c for c in data.knowledge.concepts}
        committed = data.state.committed()
        self.attempts_by_item: dict[str, list[AttemptRecord]] = {}
        for record in committed:
            self.attempts_by_item.setdefault(record.item_id, []).append(record)
        # Answered attempts with a step left (rate, reveal, self-mark, correct) stay open too:
        # issuing their item again is refused until that step is done.
        self.open_items = {a.item_id for a in data.state.open_attempts()} | {
            a.item_id
            for a in committed
            if workflow_stage(a, data.knowledge.item_revision(a.item_id, a.item_revision))
        }
        # Attempts on withdrawn (flagged) items carry no evidence: planning ignores them except
        # for freshness, so a concept with only withdrawn history counts as unseen.
        self.evidence_attempts = [a for a in committed if a.unverified_reason != "item flagged"]
        self._weights = self._effective_weights()
        self._rank: dict[str, int] | None = None
        self.attempted_families = {a.family_id for a in self.evidence_attempts}
        self.worked_topics = {c for a in self.evidence_attempts for c in a.concept_ids}
        self.finish_rate = finish_pace(self.state, self.cal.tz)
        self.acquired = {
            c for a in self.evidence_attempts if a.plan_mode in TAUGHT_MODES for c in a.concept_ids
        } | {
            c
            for c, track in self.state.concepts.items()
            if any(o.passed and o.fresh and not o.assisted for o in track.history)
        }
        latest = {c: a for a in self.evidence_attempts for c in a.concept_ids}
        self.corrected = {
            c
            for c, a in latest.items()
            if a.correction_success
            and not a.could_not_start
            and a.verified
            and a.plan_mode in TAUGHT_MODES
        }
        self._by_concept: dict[str, list[Item]] = {}
        self._by_family: dict[str, list[Item]] = {}
        for i in sorted(self.items.values(), key=lambda i: i.id):
            if self.usable(i):
                self._by_family.setdefault(i.family_id, []).append(i)
                for c in i.concept_ids:
                    self._by_concept.setdefault(c, []).append(i)

    # -- time ------------------------------------------------------------------------------
    def est(self, item: Item) -> int:
        """The item's answer estimate scaled by the learner's measured time factor."""
        return max(1, math.ceil(item.est_minutes * self.pace.time_factor))

    def attempt_minutes(self, item: Item) -> int:
        return self.est(item) + correction_minutes(self.est(item))

    def example_minutes(self, example: Item | None) -> int:
        return max(3, math.ceil(0.5 * self.est(example))) if example else LESSON_MINUTES

    def multiplier(self, concept_ids: list[str]) -> float:
        """The most cautious gap multiplier of the concepts a check covers."""
        return min((self.pace.multiplier(self.course_id, c) for c in concept_ids), default=1.0)

    def finish_days(self) -> int:
        """Study days to first secure every remaining concept at the observed pace (else at
        today's budget with the planner's own estimates)."""
        left = [c for c in self.concepts if self.active(c) and self.concept_state(c) not in
                SECURE_STATES]  # fmt: skip
        if not left:
            return 0
        rate = self.finish_rate
        if rate:
            return math.ceil(len(left) / rate)
        need = sum(self.learn_cost(c) for c in left)
        return math.ceil(need / self.daily_minutes) if self.daily_minutes else len(left)

    def horizon_days(self) -> int:
        """Days the maintenance spacing aims at: to the exam, else finishing plus retention."""
        if self.cal.days_remaining is not None:
            return self.cal.days_remaining
        return self.finish_days() + RETENTION_HORIZON_DAYS

    def learn_cost(self, concept_id: str) -> int:
        """Lesson or worked example, a first attempt and two delayed checks."""
        items = self.concept_items(concept_id)
        one = min((self.attempt_minutes(i) for i in items), default=0)
        return LESSON_MINUTES + 3 * one

    # -- items -----------------------------------------------------------------------------
    def usable(self, item: Item) -> bool:
        return item.status == "active" and not self.state.is_flagged(item.id, item.revision)

    def fresh(self, item_id: str) -> bool:
        return (
            item_id not in self.attempts_by_item
            and item_id not in self.state.exposed_items
            and item_id not in self.open_items
        )

    def last_attempt_at(self, item_id: str) -> datetime | None:
        records = self.attempts_by_item.get(item_id)
        return records[-1].committed_at if records else None

    def concept_items(self, concept_id: str) -> list[Item]:
        return self._by_concept.get(concept_id, [])

    def family_items(self, family_id: str) -> list[Item]:
        return self._by_family.get(family_id, [])

    def sealed_items(self) -> list[Item]:
        return sorted((i for i in self.items.values() if i.status == "sealed"), key=lambda i: i.id)

    def committed_minutes(self, record: AttemptRecord) -> int:
        return work_minutes(
            record, self.knowledge.item_revision(record.item_id, record.item_revision)
        )

    def spent_today(self) -> int:
        today = self.cal.today
        return sum(
            self.committed_minutes(a)
            for a in self.state.committed()
            if self.cal.local_date(a.committed_at) == today
        )

    def touched_today(self) -> set[str]:
        """Concepts with work committed today: no more same-day drilling of them (a same-day
        pass never counts toward mastery; the next check waits one sleep)."""
        today = self.cal.today
        return {
            c
            for a in self.evidence_attempts
            if self.cal.local_date(a.committed_at) == today
            for c in a.concept_ids
        }

    def recent_minutes(self) -> dict[str, int]:
        """Committed minutes per queue over the last week (today included)."""
        start = self.cal.today - timedelta(days=HISTORY_DAYS)
        out = {"due": 0, "new": 0, "mixed": 0}
        for record in self.state.committed():
            queue = QUEUE_OF_MODE.get(record.plan_mode or "")
            if queue and self.cal.local_date(record.committed_at) >= start:
                out[queue] += self.committed_minutes(record)
        return out

    def mode_committed(self, mode: str) -> list[AttemptRecord]:
        return [a for a in self.state.committed() if a.plan_mode == mode]

    # -- concepts --------------------------------------------------------------------------
    def concept_state(self, concept_id: str) -> str:
        track = self.state.concepts.get(concept_id)
        return track.state if track else "untested"

    def evidence(self, concept_id: str) -> float:
        return EVIDENCE_VALUE[self.concept_state(concept_id)]

    def weak_facets(self, concept_ids) -> set[str]:
        return self.state.weak_facets(concept_ids)

    def weak_criteria(self, family_id: str) -> set[str]:
        """Criteria of this family the learner last failed."""
        tracks = self.state.criteria.get(family_id, {})
        return {cid for cid, track in tracks.items() if track.state in WEAK_STATES}

    def weakness(self, item: Item, concept_ids) -> tuple[int, int]:
        """How many weak facets and failed criteria an item checks (more: practise it first)."""
        criteria = {c.id for c in item.private.criteria}
        return (
            len(item.facets & self.weak_facets(concept_ids)),
            len(criteria & self.weak_criteria(item.family_id)),
        )

    def weight(self, concept_id: str) -> float:
        return self._weights.get(concept_id, 0.0)

    def rank(self, concept_id: str) -> int:
        """Place in the course's teaching order (`course_order`): foundations first."""
        if self._rank is None:
            ranks = material_ranks(self.knowledge.materials)
            spots = {
                c.id: position(((a.material_digest, a.page) for a in c.anchors), ranks)
                for c in self.concepts.values()
            }
            prerequisites = {c.id: c.prerequisites for c in self.concepts.values()}
            order = teaching_order(prerequisites, spots)
            self._rank = {c: n for n, c in enumerate(order)}
        return self._rank.get(concept_id, len(self._rank))

    def active(self, concept_id: str) -> bool:
        """Not set aside by the owner (deprioritised or skipped concepts get no new work)."""
        skipped = self.state.relevance.get(concept_id) == "skip"
        return concept_id not in self.state.deprioritised and not skipped

    def prerequisites_ready(self, concept_id: str) -> bool:
        return all(self.known(p) for p in self.concepts[concept_id].prerequisites)

    def known(self, concept_id: str) -> bool:
        """A revealed solution alone is insufficient evidence of prerequisite readiness."""
        return (
            self.concept_state(concept_id) in READY_STATES
            or concept_id in self.corrected
            or self.state.relevance.get(concept_id) == "skip"
        )

    def _effective_weights(self) -> dict[str, float]:
        """Exam weight for priority. Unknown-basis weights use the median known weight (else 1);
        a prerequisite inherits the weight of any not-yet-secure dependent so it cannot starve."""
        known = [c.exam_weight for c in self.concepts.values() if c.weight_basis != "unknown"]
        fallback = median(known) if known else 1.0
        own = {
            c.id: (fallback if c.weight_basis == "unknown" else c.exam_weight)
            * RELEVANCE_FACTOR.get(self.state.relevance.get(c.id, "normal"), 1.0)
            for c in self.concepts.values()
        }
        self.own_weights = own
        weights = dict(own)
        for concept in self.concepts.values():
            if self.concept_state(concept.id) in SECURE_STATES:
                continue
            for ancestor in self.ancestors(concept.id):
                weights[ancestor] = max(weights[ancestor], own[concept.id])
        return weights

    def ancestors(self, concept_id: str) -> set[str]:
        seen: set[str] = set()
        stack = list(self.concepts[concept_id].prerequisites)
        while stack:
            node = stack.pop()
            if node not in seen:
                seen.add(node)
                stack.extend(self.concepts[node].prerequisites)
        return seen

    def uncovered_fraction(self) -> float:
        total = sum(self._weights.values())
        if not self.concepts:
            return 0.0
        if total == 0:
            return sum(1 - self.evidence(c) for c in self.concepts) / len(self.concepts)
        return sum(w * (1 - self.evidence(c)) for c, w in self._weights.items()) / total
