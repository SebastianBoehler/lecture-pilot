"""In-memory study benchmark. No files, providers or learner data are accessed.

From the repository root, with the API test environment active:
    PYTHONPATH=apps/api/src:apps/api/tests python scripts/benchmark_study.py

Each operation runs once to warm up, then five times. Timings exclude setup, disk
I/O and HTTP. They describe a synthetic history, not the latency of a browser page.
"""

from datetime import timedelta
from statistics import median
from time import perf_counter

from lecturepilot.study.plan_models import CoursePlanInput, StudyBudget
from lecturepilot.study.planner import plan
from lecturepilot.study.replay import replay
from lecturepilot.study_api.concept_views import concepts_view
from study_test_helpers import T0, Stream, concept, course, item, knowledge


def measure(label, operation):
    result = operation()
    samples = []
    for _ in range(5):
        start = perf_counter()
        result = operation()
        samples.append((perf_counter() - start) * 1000)
    print(f"{label:16} {median(samples):7.2f} ms median")
    return result


def main():
    topics = [concept(f"c{i}") for i in range(150)]
    bank = knowledge(topics, [item(f"i{i}", [topics[i // 4].id]) for i in range(600)])
    stream = Stream()
    for i in range(1000):
        when = T0 - timedelta(minutes=144 * (1000 - i))
        stream.attempt(f"a{i}", f"i{i % 360}", when, confidence=3)
    subject = course((T0 + timedelta(days=14)).date())
    budget = StudyBudget(default_minutes=120, timezone="UTC")
    print(f"{len(topics)} topics, {len(bank.items)} items, {len(stream.events)} events")
    state = measure("Replay", lambda: replay(stream.events, bank, T0))
    inputs = [CoursePlanInput(course=subject, knowledge=bank, state=state)]
    today = measure("Plan", lambda: plan(inputs, T0, budget))
    view = measure(
        "Topic list",
        lambda: concepts_view(bank, state, today.course(subject.id), set()),
    )
    assert len(state.attempts) == 1000 and len(view.concepts) == len(topics)
    print(f"{len(today.course(subject.id).entries)} plan entries")


if __name__ == "__main__":
    main()
