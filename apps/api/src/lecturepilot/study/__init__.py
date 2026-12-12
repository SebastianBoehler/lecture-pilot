"""Deterministic study engine: records, event log, learner replay, shadow models, planner.

Everything here is pure logic over Pydantic records. No HTTP, no model calls. The event log
(`events.jsonl`) is the single source of learner truth; `replay` derives the learner state and
`plan` derives today's work from it.
"""
