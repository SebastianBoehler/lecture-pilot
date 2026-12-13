# Study HTTP API

The wire contract between the study engine and the web client (`apps/web/src/study/`). It
implements `STUDY-API-V2` (owner decisions of 2026-12-13) on top of v1 and the UI review
checklist. Pydantic response models live in `apps/api/src/lecturepilot/study_api/`; the
client mirrors them in TypeScript. Paths are API paths (the web app prefixes `/api`).

General rules:

- JSON unless noted. Errors are `{detail: string}`; conflicts (409) may add `attempt_id`,
  `mock_id`, `worksheet_id` or `reason`. A failed model call → 502, no provider configured
  → 503. Timestamps are ISO 8601 with offset (UTC). Exam weights are fractions 0..1.
- Writes must be same-origin (local guard). Polls may get 429/503 with `Retry-After`.
- Private item data (reference, criteria, keys, worked solutions) appears only in the
  fields marked **post-commit**. Sealed items appear only inside a sealed mock.
- `ItemView` (every item shown to the learner):
  `{id, revision, family_id: string|null, concept_ids[], form, origin, points|null,
  est_minutes, stem, subparts:[{label, stem, points?}], choices:[{id, text}], anchors[],
  variant: standard|without_choices, ordering_steps?: [{id, text}]}`.
  Review, mixed, worksheet, mock and sealed-mock views carry `family_id: null`, no concept
  ids and no anchors. A `without_choices` MCQ carries no choices (answer free text). An
  ordering item carries `ordering_steps` (shuffled per attempt, opaque ids, no labels) and
  no subparts. Anchors never point at solution or sealed files.
- `Anchor {material_digest, page, page_end?, path?}` is an in-app reference; there are no
  external links anywhere.

## Knowledge and ingestion

- `POST /courses/{cid}/knowledge/ingest` → 202 `Ingestion` (start or resume, idempotent;
  already `state: "running"`). 409 while a seal decision is pending.
- `GET /courses/{cid}/knowledge/status` → `Ingestion`
  `{state: idle|running|done|partial|failed, job_id?, started_at?, finished_at?, error?,
    revision?, stale, seal_decision_pending, seal_reason?, steps:[{name, state, done,
    total|null, calls, cached, error?}], files:[Material], counts:{concepts,
    items_authentic, items_generated, items_hidden}, cost_usd_estimate: number|null,
    warnings:[string]}`. `Material {path, kind, role|null, role_source|null, pairs_with|null,
  sealed, seal_decision_pending, page_count, pages_extracted, status:
  pending|extracting|ready|failed, error?, duplicate_of?}`. `partial` = finished with failed
  steps or files; `items_hidden` counts sealed and quarantined items. Poll while `running`.
- `PATCH /courses/{cid}/knowledge/materials/{path:path}` exactly one of `{role}`,
  `{pairs_with: string|null}`, `{sealed: bool}` → `Material` (422 otherwise, 404 for an
  unknown file). Unsealing → 409 while a sealed mock is open (`mock_id`) or the sealed
  paper is in today's plan.
- `GET /courses/{cid}/knowledge/concepts` → `{concepts:[ConceptView], edges:[{from, to,
  kind: prerequisite|confusable}]}` (prerequisite: `from` before `to`).
  `ConceptView {id, title, summary (Markdown), kind, exam_weight (share 0..1),
  raw_exam_weight, weight_basis, evidence_state, counts:{attempts, unaided_passes, failures,
  self_graded_passes}, last_attempt_at?, next_due_at?, item_count, has_lesson,
  owner_flags:{not_examined}, prerequisites[], confusable_with[]}`.
- `PATCH /courses/{cid}/knowledge/concepts/{id}` exactly one of `{title}`,
  `{not_examined: bool}` → `ConceptView` (a not-examined concept gets weight 0).
- `POST /courses/{cid}/knowledge/concepts/merge` `{into, from:[ids]}` → surviving `ConceptView`.
- `GET /courses/{cid}/knowledge/items?concept_id=` → `{items:[{item: ItemView, status:
  active|flagged|quarantined, origin, form, est_minutes, evidence_state, reserved}]}`.
  Sealed items are excluded. `reserved`: the family's last unseen item (practising it from
  the bank spends the family's delayed check).
- `POST /courses/{cid}/knowledge/items/{id}/flag` `{reason}` → 204 (withdraws the item and
  voids evidence on that revision).
- `GET /courses/{cid}/knowledge/pages/{digest}/{page}` → `{material_digest, page, path,
  page_count, text, image_url?}`; `GET .../pages/{digest}/{page}/image` → PNG. Sealed and
  solution files → 404. `GET /courses/{cid}/knowledge/search?q=` → `{query, hits:[{
  material_digest, page, path, excerpt}]}` over open, non-solution pages only.

## Plan

- `GET /study/settings` / `PUT /study/settings` `{daily_minutes: 0..1440, timezone}`. The
  timezone defaults to the host zone; unknown IANA names → 422.
- `GET /study/today?timezone=&locale=de|en` → `TodayView {date, generated_at, timezone,
  daily_minutes, total_minutes, allocations:[...], courses:[CourseToday]}`.
  `CourseToday {course_id, title, exam_date?, ready, days_remaining?, status?, phase?,
  minutes, planned_minutes, spent_today_minutes, mixed_share, entries:[EntryView],
  pending:[EntryView], displaced:[{entry, reason}], uncovered:[{concept_id, title,
  exam_weight, state, at_risk, reason}], needs_another_problem:[...], messages[],
  open_worksheet_id?}`. `ready: false` = no knowledge base yet. `messages` follow `locale`
  and never contain raw ids (uncovered/needs reasons stay English).
  `EntryView {entry_id, course_id, kind, mode, label, public_reason, reason?, item_ids[],
  item_id?, concept_ids[], concept_id?, attempt_ids[], attempt_id?, worked_example_item_id?,
  est_minutes, hide_method_title, variant, due_on?, overdue_days?, mock_id?, worksheet_id?}`
  - `kind` ∈ `resume, review, learn, lesson, probe, mixed, placement, mock, sealed_mock,
    error_review`; `mode` is the issue mode to send (null for `lesson`).
  - A `resume` entry with `mock_id` or `worksheet_id` stands for a whole open set (no
    items): open the mock or worksheet. Set attempts never appear as single resume rows.
  - `item_id` is the first item of the entry not yet attempted today.
  - With `hide_method_title`, `label`/`public_reason` are neutral ("Mixed problem 3") and
    `reason` is omitted; concept ids are still sent for navigation but must not be shown.
- `POST /courses/{cid}/study/overrides` `{kind: skip_placement}` or
  `{kind: set_course_minutes, value: 0..1440}` → 204.

## Attempt lifecycle (`/courses/{cid}/study/attempts`)

- `POST /attempts` `{item_id?, mode?, entry_id?, timezone?}` → `AttemptView` (201 new, 200
  the existing open attempt on that item). With `entry_id` the server resolves today's entry
  (send the same `timezone` as to `/study/today`), its next item, mode and variant. Modes:
  `placement|new|review|probe|mixed|lesson`; `lesson` = practice while teaching is visible
  (at most `supported`, never independent credit). 409 `{mock_id}` under exam conditions,
  409 `{mock_id|worksheet_id}` when the item's open attempt belongs to a set, 409
  `{attempt_id}` when a set would take an item open elsewhere.
- **Set attempts** (`mock_id`/`worksheet_id` set): `answer`, `confidence`, `reveal`, `help`
  (and the tutor) return 409 with the set id until the set is submitted or finished.
- `GET /attempts/{aid}` → `AttemptView {attempt_id, course_id, stage, mode, variant, item:
  ItemView, help_used:[level], help:[{level, content_markdown, source_item_id?,
  before_commit, at}], answer?: {markdown, images:[url], choice?, numeric?, ordering?,
  could_not_start}, confidence?, reveal?, criteria_met?, self_mark: pending|saved|skipped,
  grade?, correction?: {markdown, choice?, success, feedback_markdown}, correction_allowed,
  assisted, paper, mock_id?, worksheet_id?, issued_at, committed_at?}`.
  Stages: `issued` → `committed` → `rated` (confidence given, could-not-start, or paper) →
  `revealed` (self-mark outstanding) → `graded` (self-mark done, machine grade pending or
  failed) → `correcting` (one correction expected) → `done`.
- `POST /attempts/{aid}/help` `{level: prompt|cue|sibling_worked_example|worked_step}` →
  `{level, content_markdown, source_item_id?, before_commit, at}`. Before commit it marks the
  attempt assisted; after commit only `sibling_worked_example` and `worked_step` (no effect
  on the evidence). Persisted and returned in `AttemptView.help`. 502 if the hint model fails.
- `POST /attempts/{aid}/answer` multipart: `idempotency_key`, `markdown` (may be empty),
  `could_not_start` (`"true"|"false"`), `choice?`, `numeric?`, `ordering?` (JSON array of
  step ids), `images[]` (PNG/JPEG, ≤ 8 × 10 MB) → `AttemptView`. The same payload again is
  a no-op; another payload → 409. "Could not start" carries no other field.
- `POST /attempts/{aid}/confidence` `{confidence: 1..4}` → `AttemptView` (after commit,
  before any feedback; 409 for could-not-start).
- `POST /attempts/{aid}/reveal` `{}` → `AttemptView` with `reveal {reference_markdown?,
  worked_solution_markdown?, criteria:[{id, text, points}], criteria_source,
  option_explanations?, correct_choice?, correct_choice_text?, choices? (MCQ options, also
  for `without_choices`), numeric_answer?, ordering_solution?: [step id]}`; starts grading.
- `POST /attempts/{aid}/self-mark` `{criteria_met[]}` or `{skip: true}` → `AttemptView`.
- `GET /attempts/{aid}/grade` → `GradeView {status: pending|done|failed|none, grader?,
  verdicts:[{criterion_id, met, quote?}], score?, max_score, named_error?, error_severity?:
  minor|major|conceptual, correction_hint?, uncertain, disputed, outcome, verified,
  withheld, error?}`. `withheld: true` (no verdicts, score or error) until the self-mark is
  saved or skipped. `none` = no machine grade (paper item without photo).
- `POST /attempts/{aid}/regrade` (alias `POST .../grade`) → `GradeView`; retries a failed or
  missing grade only.
- `POST /attempts/{aid}/dispute` `{reason?}` → `GradeView`. A self/model disagreement is
  already `disputed`: `resolve` works directly.
- `POST /attempts/{aid}/resolve` `{resolution: upheld|voided}` or `{resolution: overturned,
  criteria_met[]}` → `GradeView`.
- `POST /attempts/{aid}/correction` JSON `{markdown, choice?}` → `{success,
  feedback_markdown}`. One correction when the grade shows an error; a wrong MCQ choice needs
  the right `choice` plus a one-line `markdown` why, repeatable until right.
- `GET /attempts/{aid}/images/{name}` → `image/png|jpeg` (answer images and paper photos).

## Mocks (`/courses/{cid}/study/mocks`) and worksheets

- `POST /mocks` `{kind: mock|sealed, delivery: browser|paper, timed: bool, minutes?: 5..600,
  concept_ids?, include_generated?, outside_window_ok?}` → 201 `SetView` (200 with the open
  mock if one exists). Selection: weight-proportional minutes per concept, past exams then
  exercise sheets (generated only on request), avoiding items seen in the last 7 days and
  repeated families, interleaved by concept. `sealed` = the sealed paper in page order; on
  demand outside its planned window it needs `outside_window_ok: true` (else 409
  `{reason: "outside_window"}`); a written sealed paper → 409.
- `GET /mocks` → `{mocks:[MockSummary], now}` open first. `MockSummary {mock_id, course_id,
  kind, delivery, timed, minutes, created_at, started_at?, ends_at?, now, state:
  ready|open|finished|submitted, gating, exam_conditions_until?, submitted_at?,
  finished_at?, items}`. `gating`: exam conditions hold now (timed or sealed, not closed,
  not past `ends_at` + 2 min); `exam_conditions_until`: when they lift by themselves.
- `GET /mocks/{mid}` → `SetView {kind: mock|sealed|worksheet, mock_id?, worksheet_id?,
  course_id, delivery, timed, minutes?, created_at, started_at?, ends_at?, now, state,
  gating, exam_conditions_until?, finished_at?, submitted_at?, solutions_opened_before?,
  items:[ItemView], attempts:{item_id: attempt_id}, answers:{item_id: Answer},
  results?:[AttemptView], summary?, selection_note, worked_example_ids[]}`. `items` and
  `results` share one order. Reading an expired browser mock submits it on the server.
- `POST /mocks/{mid}/start` → `SetView`: starts a timed paper mock's clock (state `ready`
  until then, so printing costs no exam time). Other mocks start at creation.
- `PUT /mocks/{mid}/answers/{item_id}` multipart: answer fields, `keep_images` (JSON array of
  image URLs from earlier responses) and `images[]` (new files only) → `Answer` whose
  `images` are URLs: the kept refs in order, then one ref per new file in upload order
  (identical files share a stored blob). Browser mocks only; 409 after submit or deadline.
- `POST /mocks/{mid}/submit` `{confidence?: {item_id: 1..4}}` → `SetView` (browser;
  idempotent). Commits every draft (empty = could not start), rates, reveals, grades.
- `POST /mocks/{mid}/finish` `{confidence?: {item_id: 1..4}}` → `SetView` (paper;
  idempotent). Commits and reveals every item; then self-grade each:
  `POST /mocks/{mid}/items/{item_id}/self-grade` `{criteria_met[], points?}` → `AttemptView`;
  optional `POST /mocks/{mid}/items/{item_id}/photo` multipart `images[]` → `AttemptView`
  (model grade in the background; agreement verifies the self-grade, disagreement is
  disputed). One photo grade per item.
- `GET /mocks/{mid}/pdf` and `/solutions/pdf` (`?format=html`). Browser mocks: solutions
  only after submit. Paper: opening solutions before `finish` is logged as
  `help_opened(solution)` and makes every attempt assisted.
- `GET /mocks/{mid}/images/{name}` → draft images.
- `summary {items, graded_items, score, max_score, verified_score, self_graded_score,
  by_concept:[{concept_id, title, score, max_score, items, named_errors[]}],
  agreement:[{item_id, attempt_id, self_criteria?, model_criteria?, agree?, verified}]}`.
  Model criteria appear only after the self-grade.
- Worksheets: `POST /study/today/worksheet` `{course_id?, entry_ids?, timezone?}` → 201
  `SetView` (200 with the open worksheet of that course and plan date). One `worksheet`
  attempt per planned problem not yet attempted today and not open elsewhere; learn
  entries print their worked example first (logged as studied). `GET
  /study/worksheets?open=true` → `{worksheets:[{worksheet_id, course_id, plan_date,
  created_at, finished_at?, items}]}`; `GET /study/worksheets/{wid}` → `SetView`; `/pdf`,
  `/solutions/pdf`, `/finish`, `/items/{item_id}/self-grade`, `/items/{item_id}/photo`
  as for paper mocks (keys are item ids). Worksheets never gate.
- While a mock gates, the tutor, lessons, new practice and pre-commit help for the course
  return 409 `{detail, mock_id}`.

## PDFs

Sheets compile through the bounded local Tectonic worker or the compiler service, never in
the API process (`X-LecturePilot-Renderer: tex`). Without a TeX renderer, or when a sheet
cannot be typeset even as plain text, the same URL returns the print view (`text/html`,
`X-LecturePilot-Renderer: html`, `X-LecturePilot-Renderer-Reason`); `?format=html` always
returns it. The print view shows math as its LaTeX source.

## Lessons

- `GET /courses/{cid}/lessons/{concept_id}` → 200 `{concept_id, markdown, generated_at,
  sources:[Anchor], item_ids[]}` or 202 `{status: "generating"}`. GET starts generation;
  poll while the body has `status`. A failed generation → 502 `{detail}` until
  `regenerate`. A lesson whose checks were withdrawn or flagged regenerates on the next GET.
  409 `{mock_id}` while a mock gates; 409 when no open course page covers the concept.
- `POST /courses/{cid}/lessons/{concept_id}/regenerate` → 202; the next GET answers 202.
- One structured call without tools sees the concept, up to six open pages anchoring it
  (never sealed, solution or past-exam pages) and the public fields of up to six candidate
  checks: active, non-past-exam items of the concept, generated first, never a family's
  last unseen item. The backend rejects components with the wrong item form, a check used
  twice, sources that were not supplied, fences, HTML or external links in prose, and any
  copied reference line (or, for embedded checks, the numeric answer or MCQ key text).
- Markdown: `# title`, `## sections`, and after them version-1 fences
  `:::component\n{"version":1,"id","type","title"?,"prompt"?,"data"}\n:::`.
  `mcq_check`, `numeric_answer`, `ordering` and `formula_answer` (free response,
  derivation, explain, recall) take `{item_id}`; `faded_worked_example` `{item_id,
  steps?:[{title, text}]}` (a `prompt` when there are no steps); `predict_reveal`
  `{reveal}`; `function_plot` `{function: linear|quadratic|sine|exponential, a, b, c}`
  (y = a·f(b·x) + c); `step_trace` `{steps}`. Ids hash the type and item (or title), so
  they stay stable across regeneration. Issue inline checks with `mode: "lesson"`: their
  evidence caps at `supported`.

## Tutor

`POST /courses/{cid}/study/tutor/stream` `{message, attempt_id?, concept_id?, history_id?,
assisted?}` → `application/x-ndjson`, one JSON object per line:

- `{type: "activity", tool}` — a real tool call (`read_page` or `search`).
- `{type: "delta", text}` — append to the reply.
- `{type: "result", result: {message, citations:[{material_digest, page, path, excerpt}],
  history_id}}` — final; citations are the open pages the tutor actually read.
- `{type: "error", message}` — the model failed after the stream started.

Gating (409 `{detail, attempt_id?|mock_id?|worksheet_id?}` before streaming): any request
while a mock gates; an attempt of an open mock or worksheet; an `issued` attempt without
`assisted: true` (with it: recorded as `help_opened(tutor)` and once in the attempt's
`help` list, so the attempt becomes assisted); a `committed`/`rated` attempt until the
reveal; a concept request while an issued practice attempt on that concept is open, without
`assisted: true` (with it: recorded on each such attempt). Requests with neither attempt
nor concept are not gated by open attempts. `history_id` is bound to its attempt and
concept (409 otherwise); the last 20 turns are replayed. Before the reveal the tutor sees
only the public stem; after it, the learner's answer, reference, criteria and named error.
Sealed and solution files are never readable by its tools.

## Worked examples

`GET /courses/{cid}/study/worked-examples/{item_id}` → `{item: ItemView,
worked_solution_markdown, reference_markdown, criteria[]}` for a worked example in today's
plan or an item whose solution the learner has already seen. Opening it is logged as
studied (`help_opened(solution)` after commit): the item is no longer fresh. 409 while a
mock gates, when it is not planned or seen, or while the item has an open attempt;
sealed items → 404.

## Progress, diagnostics and usage

- `GET /courses/{cid}/study/progress` → `{coverage:{detail:{total_weight,
  weight_with_any_pass, weight_with_independent_pass, weight_demonstrated,
  weight_untested, concepts:[{concept_id, title, exam_weight, weight_share, weight_basis,
  state, item_count, attempts}], untested_concepts[], unknown_weight_concepts[]},
  by_weight, independent_weight, demonstrated_weight, touched_weight},
  calibration:[{confidence, rated, verified, full_credit, unverified, summary}],
  offloading:{attempts_committed, unaided_attempts, assisted_attempts,
  solution_or_worked_step_before_attempt, before_commit_by_level, after_commit_by_level},
  error_log:[{attempt_id, item_id, item_revision, concept_ids, ts, named_error,
  error_severity, correction_hint, verified, corrected}], self_graded:{passes,
  verified_passes, by_concept}, concepts:[ConceptView]}`. Coverage fractions are shares of
  exam weight (0..1). `self_graded.passes` counts full self-marks no grade verified: they
  schedule reviews but earn no mastery credit, so they are shown apart.
- `GET /courses/{cid}/study/diagnostics` → `{experimental: true, as_of, log_loss:{fsrs,
  elo}, predictions:[{model, attempt_id, ts, key, p, outcome, assisted}],
  fsrs_retrievability, elo_theta, elo_b}`. Shadow models only: they never drive the plan.
- `GET /usage` → `{local_date, today, total, by_course, by_stage, unreadable_rows}`; each
  is `{calls, input_tokens, output_tokens, total_tokens, cached_input_tokens,
  cache_write_input_tokens, estimated_cost_usd, unpriced_calls, unknown_token_calls}`.
  Stages include `study.grade`, `study.hint`, `study.correction`, `study.lesson`, `study.tutor`
  and `ingest.*`.

Tests use fake model seams. `scripts/study_models_smoke.py` is an opt-in live check of the
hint, grade, lesson and tutor calls on synthetic data (not part of CI).
