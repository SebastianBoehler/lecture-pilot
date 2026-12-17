# AGENTS.md

Rules for coding agents working on LecturePilot. Keep this file current when setup,
tests, workspace layout or module ownership change. The nearest `AGENTS.md` wins;
explicit user instructions in chat override it.

## Product

LecturePilot is a self-hosted, open-source exam tutor for **one learner**. The learner
creates a course with an exam date (time per course is learned from their sessions), uploads everything they have
(slides, scripts, notes, exercise sheets, solutions, past exams, formula sheets, photos),
and studies until the exam. There is no professor, no login, no database and no
university integration. Do not reintroduce them.

Target loop (see [study core design](docs/study-core.md)):

```txt
course + exam date -> upload all material -> full extraction -> material roles + sealed
past exam -> concept graph with exam weights -> item bank (authentic items first)
-> bounded placement -> system-owned daily plan per course -> attempt-first item cards
-> criterion grading with named errors -> correction -> one-sleep mastery checks and
spaced, interleaved review -> mock exams
```

The design optimises **unaided, delayed, exam-shaped performance and exam coverage**, not
the quality of a single tutor turn. Evidence and reasoning live in `docs/research/`
(start with the 2026-12-13 notes).

## Setup and run

See [README.md](README.md) for the local start, provider keys and workspace location, and
[apps/api/README.md](apps/api/README.md) for the HTTP contract. The frontend never talks
to model providers; all model calls go through `lecturepilot.llm`.

- Python env: `uv sync --project apps/api --locked --extra test`, then activate
  `apps/api/.venv`. Run `uv lock --project apps/api` after dependency changes.
- `lecturepilot serve` serves the built web app and the API on one loopback origin. In
  development, Vite proxies `/api` to the API and preserves the Host header.
  Run one API process per workspace: grading claims, set recovery and lesson jobs are
  process-local. Stored answers are checked against their committed digest before use.
- TeX compiles only in the bounded local Tectonic worker or the isolated compiler service.
  MarkItDown reads Office documents locally. Whistle dictation assets download on first use.
- `npm run test:e2e` runs the Playwright home and grading tests (install Chromium first); it is not part
  of `verify:web`.

## Repository map

```txt
apps/api/                 FastAPI backend (local owner, courses, materials, study engine)
apps/web/                 React/Vite learner app
apps/latex-compiler/      Isolated, bounded TeX-to-PDF service (never compile TeX in the API)
apps/document-converter/  Optional isolated Office/PDF/OCR conversion service
deploy/                   Local-only Compose (loopback)
docs/                     Design docs and dated research notes
scripts/                  Local start, changelog/docs checks, benchmarks, synthetic demo course
```

Backend packages under `apps/api/src/lecturepilot/`:

```txt
core/      local owner context, local request guard, storage layout, durable files, uploads
courses/   courses (exam fields) and material upload/index
study/     learner engine: records, event log, replay, evidence states, planner, shadow models
  ingest/  course ingestion workflow: extraction, roles, sealing, items, concept graph
study_api/ study HTTP layer: attempts, grading, help, plan, mocks, worksheets, lessons, tutor,
           live voice (voice_*.py) and the shared tutor/canvas tools (tutor_tools.py)
sources/   extraction primitives (PDF, LaTeX, Office via services, OCR, normalisation)
llm/       provider gateway, structured outputs, usage log, generation slots, images,
           OpenAI Realtime calls and sideband (realtime.py)
canvas/    Markdown canvas format, components, math/asset validators
tutor/     tutor harness primitives (typed tools, prompt cache ordering, turn budget)
learner/   learning profile and memory
exams/     practice-exam LaTeX/PDF helpers
```

The study wire contract is [docs/study-api.md](docs/study-api.md) (sets in [docs/study-sets.md](docs/study-sets.md)), with the plan surface in
[docs/study-today.md](docs/study-today.md) and plan text codes in
[docs/study-plan-codes.md](docs/study-plan-codes.md); keep them current with `study_api/`
route and model changes, and [docs/voice.md](docs/voice.md) for the live voice tutor (server-side
SDP exchange and sideband; tools never run in the browser). The server owns scheduling: never add a learner decision about when
to review, and render plan text from `{code, params}`, never from English strings. The learner screens live under `apps/web/src/study/`. Use the shared TanStack Query
client and `useJob` for cancellable polling. See [study UI integration](docs/study-ui.md)
for wire formats, attempt boundaries and fake-API tests.

## Workspace image

All state lives under the workspace root (default `.lecturepilot/`). Files are the source
of truth; there is no database.

```txt
settings.json
model-usage.jsonl
courses/<course-id>/
  course.json
  source/{uploads/, normalized/, source-index.json}
  knowledge/{materials.json, pages/<digest>/, revision.json,
             overrides.json, ingest/}
  areas.json
  lessons/<concept-id>.{md,json}
  study-cache/hints/<item-id>@<revision>[~<context>].json, study-cache/posters/<concept-id>.json
users/<user-key>/
  profile.json, memories/
  study/worksheets/<worksheet-id>.json
  courses/<course-id>/study/
    events.jsonl
    answers/<attempt-id>/, attempts/<attempt-id>.json
    mocks/<mock-id>.json, mocks/<mock-id>/images/
    pdf/<sheet-id>/, tutor/<history-id>.json
```

`knowledge/revision.json` v2 atomically stores the graph, notes, private items and history.
The reader also accepts v1 courses with separate concept and item files until the next build.

Never commit `.lecturepilot/`, `local-course-materials/` or any private course material.

## Study engine invariants

- **Learner state is a pure replay** of the append-only `events.jsonl`. Do not store
  derived progress as mutable truth. Event writes are atomic, durable before they are
  acknowledged, idempotent per attempt, and bound to an issued attempt for the same item.
- **Mastery labels come only from evidence states**: untested → needs_work → supported →
  independent_once → demonstrated_after_delay (≥2 fresh unaided passes on distinct items,
  ≥24 h apart, ≥1 applied/exam-style) → relearning after a later verified unaided failure.
  Any help on an item before its commit (from any tab) makes the attempt assisted; help
  timing comes from the log, not the client flag. Uncertain or disputed grades give no
  credit; disputes stay open until an explicit resolution. Repeating the same item never
  gives independent credit. Replay orders by timestamp, then log order, never by id.
- **FSRS and Elo are shadow models**: computed and logged against outcomes, shown in
  diagnostics, never used for labels or scheduling until validated on the owner's data.
- **The planner is a pure function** of state, knowledge, courses, time and budget. Its
  spacing rules are heuristics (near-uniform gaps of about 0.2 × days remaining, minimum
  one day; failures and high-confidence errors next day; final retrieval window before the
  exam). Every planned entry carries a human-readable reason. Never schedule past the exam.
- **Attempt first.** Answers are committed before any reference, grade or tutor help is
  shown; confidence is rated after commit and before feedback. The tutor gives full help
  only after a commit, or as explicitly recorded assisted help.
- **Private item data never leaks.** Reference solutions, criteria, keys and sealed
  material never reach learner-visible payloads, other items' prompts, asset URLs or tool
  outputs before they are due. A sealed past exam (and a single exam whose seal decision is
  still pending) is sent to a model only in isolated extraction calls: that paper, its own
  solution and the concept list for tagging. It and anything derived from it never reach
  lessons, generated items, the tutor, search, page views, worked examples, hints, exam
  weights, planner priorities or any other model call until the sealed mock starts. Test
  this with distinctive strings.
- **Full extraction.** Item and concept extraction read every page and record coverage.
  Never infer absence from a sample.
- **Grading** names the error, its severity and one correction. Deterministic checks for
  MCQ/numeric; model rubric grading with per-criterion verdicts and quotes; the learner
  self-marks against a criterion checklist; disagreement becomes a dispute, not credit.
- **Authentic before generated.** Exercise-sheet and past-exam items, with their real
  solutions as worked examples, come before generated items. Generated items get
  deterministic checks, at most one critic call and one repair; failures stay hidden.
- **Interactive components that produce evidence are typed** and server-graded.
  Free-form generated widgets, if added, run sandboxed and never produce mastery evidence.

## Model calls

Ingestion steps, storage and service API: [course ingestion](docs/ingestion.md).

- Workflows, not agents: ingestion, extraction, grading and lesson generation are fixed
  sequences of structured calls with no tools, shell or network. Repairs are stateless
  (current artifact + findings). Saved artifacts are resume points.
- Use provider-native structured output. Validate ids and references server-side.
- Keep stable instructions and course excerpts before the prompt-cache boundary and
  learner-specific content after it. Record every provider request in the usage log.
- Fail clearly when a provider key or service is missing; never fake a response.

## Security

- The API serves only the local owner: loopback, allowed Host, exact same-origin writes,
  cross-site requests rejected. `core.local_owner.request_context` is the single seam for
  any future hosted sign-in. Do not add accounts.
- Treat uploads, PDFs, TeX, Office files and images as untrusted. TeX compiles only in the
  isolated compiler; conversion only in the converter or a bounded subprocess.
- Reject hidden paths, absolute paths, `..`, symlinks, unsupported suffixes and oversized
  files. Storage ids map injectively to paths.
- Never take the course lock or parse sources inside `async def`; use worker threads.
  Never parse sources while holding the course lock: snapshot, parse, re-check.
- Never log learner answers or course text in usage or diagnostic logs.

## Engineering standards

- Tests first where behavior is specified; reproduce bugs with a failing test.
- Keep code and authored docs under 300 lines per file; split by ownership.
- Surgical diffs. Remove dead code, stale paths and fake fallbacks once the real path exists.
- Pydantic models at API boundaries, TypeScript types in the UI, explicit formats for files.
- Check current official docs before changing provider, framework or storage behavior.
- Support light and dark mode; compact, readable controls; no decorative chrome in the
  learning workspace.
- Conventional commits (`feat:`, `fix:`, `refactor:`, `test:`, `docs:`, `chore:`),
  grouped by logical change.

## Verification

```bash
npm run verify:fast
npm run verify:api
npm run verify:web
npm run verify:full
```

For a deterministic, in-memory timing check, run
`PYTHONPATH=apps/api/src:apps/api/tests python scripts/benchmark_study.py` in the API environment.
Model quality uses benchmarks, never flaky CI gates. Before finishing, state what was
verified and what was not.
