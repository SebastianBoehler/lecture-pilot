"""HTTP layer and orchestration of the study engine (see docs/study-api.md).

The pure engine (`lecturepilot.study`) stays free of HTTP and model calls. This package owns
the learner-side files next to the event log, the wire models, model-backed grading, hints,
lessons and the tutor, mocks and worksheets, and the FastAPI routes.
"""
