# Study HTTP API

The wire contract between the study engine and the web client (`apps/web/src/study/`). It
implements `STUDY-API-V2` (owner decisions of 2026-12-13) on top of v1 and the UI review
checklist. Pydantic response models live in `apps/api/src/lecturepilot/study_api/`; the
client mirrors them in TypeScript. Paths are API paths (the web app prefixes `/api`).

General rules:

- JSON unless noted. Errors are `{detail: string}`; 409s may add `code`, `attempt_id`,
  `mock_id`, `worksheet_id` or `reason`. Other coded errors carry `detail: {code, ...}`:
  500 `answer_damaged` (a committed answer is missing or fails its commit digest: never
  shown or graded), 404 `no_worked_example`, 502 `lesson_failed`. Model failure → 502, no
  provider → 503. Times are ISO 8601 (UTC). Exam weights are fractions 0..1 (zero total → 0).
- One local API process owns a workspace (the supported deployment; writes serialise on an
  in-process course lock). Writes must be same-origin; polls may get 429/503 + `Retry-After`.
- Private item data (reference, criteria, keys, worked solutions) appears only in the
  fields marked **post-commit**. Sealed items appear only inside a sealed mock.
- `ItemView` (every item shown to the learner):
  `{id, revision, family_id: string|null, concept_ids[], form, origin, points|null,
est_minutes, stem, subparts:[{label, stem, points?}], choices:[{id, text}], anchors[],
variant: standard|without_choices, ordering_steps?: [{id, text}], final_answer?:
number|expression, asks_working}`. `final_answer` names the answer field to show;
  `asks_working: true` means the rubric also grades the working behind a number or choice
  (show a working field; the criteria stay private).
  Review, mixed, worksheet, mock and sealed-mock views carry `family_id: null`, no concept
  ids and no anchors. A `without_choices` MCQ carries no choices. An ordering item (only
  when its solution states an order of unique step labels) carries `ordering_steps`
  (shuffled per attempt, opaque ids) and no subparts. Anchors never hit solution/sealed files. An attempt's item carries `anchors` only after the
  reveal (empty before; sources point at the answer).
- `Anchor {material_digest, page, page_end?, path?}` is an in-app reference; there are no
  external links anywhere.

## Knowledge and ingestion

- `POST /courses/{cid}/knowledge/ingest` → 202 `Ingestion` (start or resume, idempotent;
  already `state: "running"`). 409 while a seal decision is pending.
- `GET /courses/{cid}/knowledge/status` → `Ingestion`
  `{state: idle|running|interrupted|done|partial|failed, job_id?, started_at?, finished_at?, error?,
revision?, stale, seal_decision_pending, seal_reason?, steps:[{name, state, done,
total|null, calls, cached, error?}], files:[Material], counts:{concepts,
items_authentic, items_generated, items_hidden}, cost_usd_estimate: number|null,
warnings:[string]}`. `Material {path, kind, role|null, role_source|null, pairs_with|null,
sealed, seal_decision_pending, page_count, pages_extracted, status:
pending|extracting|ready|failed, error?, duplicate_of?}`. `partial` = finished with failed
  steps or files; `interrupted` = status says running but no job runs (restart): retry.
  Null `role`/`role_source` = not classified; null `total` = unknown. A lone past exam is
  quarantined while its seal decision is pending; `items_hidden` counts sealed and
  quarantined items. Poll while `running`.
- `PATCH /courses/{cid}/knowledge/materials/{path:path}` exactly one of `{role}`,
  `{pairs_with: string|null}`, `{sealed: bool}` → `Material` (422 otherwise, 404 for an
  unknown file, 409 for a role on an unclassified or failed file). Unsealing, and any role
  or pairing edit of a sealed file, → 409 while a sealed mock is open (`mock_id`) or the
  sealed paper is in today's plan.
- `GET /courses/{cid}/knowledge/concepts` → `{concepts:[ConceptView], edges:[{from, to,
kind: prerequisite|confusable}]}` (prerequisite: `from` before `to`).
  `ConceptView {id, title, summary (Markdown), kind, exam_weight (share 0..1),
raw_exam_weight, weight_basis, evidence_state, counts:{attempts, unaided_passes, failures,
self_graded_passes}, delayed_passes, facets:[{facet, state, delayed_passes,
observations}], last_attempt_at?, next_due_at?, item_count, has_lesson,
owner_flags:{not_examined}, prerequisites[], confusable_with[]}`. `delayed_passes` (0..2)
  counts one-sleep mastery steps; `facets` is the evidence per kind of thinking (`recall,
explain, apply, transfer, discriminate`, `unknown` for attempts graded before facets).
- `PATCH .../concepts/{id}` one of `{title}`, `{not_examined: bool}` (weight 0) and `POST
.../concepts/merge` `{into, from:[ids]}` → the (surviving) `ConceptView`.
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

Settings, overrides, `GET /study/today` and `POST /study/today/more` are specified in
`study-today.md`; plan text codes in `study-plan-codes.md`.

## Attempt lifecycle (`/courses/{cid}/study/attempts`)

- `POST /attempts` `{item_id?, mode?, entry_id?, timezone?}` → `AttemptView` (201 new, 200
  the open attempt issued the same mode, variant and revision). With `entry_id` the server
  resolves today's entry (same `timezone` as `/study/today`): next item, mode, variant.
  Modes: `placement|new|review|probe|mixed|lesson` (`lesson`: beside visible teaching, at
  most `supported`; `placement` only with an `entry_id`, else 409). 409 `{code: "attempt_open_elsewhere", attempt_id, mode}` when the
  item is open another way or answered but unfinished (never silently reused), 409
  `{mock_id}` under exam conditions, 409 `{mock_id|worksheet_id}` for an open set's item.
- **Set attempts** (`mock_id`/`worksheet_id` set): `answer`, `confidence`, `reveal`, `help`
  (and the tutor) return 409 with the set id until the set is submitted or finished.
- `GET /attempts/{aid}` → `AttemptView {attempt_id, course_id, stage, mode, variant, item:
ItemView, help_used:[level], help:[{level, content_markdown, source_item_id?,
before_commit, at}], answer?: {markdown, images:[url], choice?, numeric?, ordering?,
could_not_start}, confidence?, reveal?, criteria_met?, self_mark: pending|saved|skipped|not_needed,
grade?, correction?: {markdown, choice?, success, feedback_markdown}, correction_allowed,
assisted, paper, mock_id?, worksheet_id?, issued_at, committed_at?}`.
  Stages: `issued` → `committed` → `rated` (confidence given, could-not-start, or paper) →
  `revealed` (self-mark outstanding) → `graded` (self-mark done, machine grade pending or
  failed) → `correcting` (one correction expected) → `done`.
- `POST /attempts/{aid}/help` `{level: prompt|cue|sibling_worked_example|worked_step}` →
  `{level, content_markdown, source_item_id?, before_commit, at}`, kept in
  `AttemptView.help`. Before commit it marks the attempt assisted; after commit only
  `sibling_worked_example` and `worked_step` (409 `confidence_required` until rated). 404
  when no spare sibling exists or a first step would give the answer away; 502 model failure.
- `POST /attempts/{aid}/answer` multipart: `idempotency_key`, `markdown` (may be empty),
  `could_not_start` (`"true"|"false"`), `choice?`, `numeric?`, `ordering?` (JSON array of
  step ids), `images[]` (complete PNG/JPEG, ≤ 8 × 10 MB; else 415/413) → `AttemptView`. The
  same payload again is a no-op; another → 409. "Could not start" carries no other field.
- `POST /attempts/{aid}/confidence` `{confidence: 1..4}` → `AttemptView` (after commit, before
  feedback; 409 for could-not-start).
- `POST /attempts/{aid}/reveal` `{}` → `AttemptView` with `reveal {reference_markdown?,
worked_solution_markdown?, criteria:[{id, text, points, facet?, required}], criteria_source,
option_explanations?, correct_choice?, correct_choice_text?, choices? (MCQ options, also
for `without_choices`), numeric_answer?, ordering_solution?: [step id]}`; starts grading.
  409 `{code: "confidence_required"}` for an answered attempt outside a set until rated.
- `POST /attempts/{aid}/self-mark` `{criteria_met[]}` or `{skip: true}` → `AttemptView`.
  Paper attempts cannot skip: 409 `{code: "self_grade_required"}`. An attempt a certain
  answer-key grade settled (`self_mark: not_needed`) has no self-mark: 409.
- `GET /attempts/{aid}/grade` → `GradeView {status: pending|done|failed|none, grader?,
verdicts:[{criterion_id, met, outcome: met|unmet|unclear|not_elicited, basis?:
deterministic|quote|region|judgement|owner, quote?, region?: {image, box?}}], score?, max_score, named_error?, error_severity?:
minor|major|conceptual, correction_hint?, uncertain, disputed, outcome|null, verified,
withheld, dispute_allowed, error?}`. Until the self-mark is saved or skipped (unless a
  certain answer-key grade settled the attempt) every
  projection (grade, attempt, set results, progress, diagnostics) shows `withheld: true`,
  `outcome: null` and no verdicts, score or error. Resolved grades show the effective
  verdicts. Only `met` earns credit; an `unclear` required criterion withholds the concept's
  evidence instead of failing it. `none` = no machine grade (paper without photo). An exact
  check (choice, number with unit, final expression, step order) decides only the rubric's
  single `result` criterion (two result criteria, or an unreadable reference unit, go to the
  grader); a model `met` needs a quote found in a submitted field (typed answer, final
  answer, chosen option, step order) or a region on an answer image, else it is `unclear`.
- `POST /attempts/{aid}/regrade` (alias `POST .../grade`) → `GradeView`: the only retry of a
  failed or missing grade. `POST .../dispute` `{reason?}` → `GradeView` when
  `dispute_allowed` (else 409). A self/model disagreement is already `disputed`.
- `POST /attempts/{aid}/resolve` `{resolution: upheld|voided}` or `{resolution: overturned,
criteria_met[]}` → `GradeView`. An overturn (the learner's own verdict) that credits a
  criterion is shown with `basis: owner` but stays `outcome: unverified`, `verified: false`:
  it schedules practice and is never mastery evidence.
- `POST /attempts/{aid}/correction` JSON `{markdown, choice?}` → `{success,
feedback_markdown}`. One correction when the grade shows an error; a wrong MCQ choice needs
  the right `choice` plus a one-line `markdown` why, repeatable until right. The check sees
  the original answer (all fields and photos) and the missed criteria.
- `GET /attempts/{aid}/images/{name}` → `image/png|jpeg` (answer images and paper photos).

## Mocks (`/courses/{cid}/study/mocks`) and worksheets

- `POST /mocks` `{kind: mock|sealed, delivery: browser|paper, timed: bool, minutes?: 5..600,
concept_ids?, include_generated?, outside_window_ok?, timezone?}` → 201 `SetView` (200 with
  the open mock). Selection: weight-proportional minutes per concept, past exams then
  exercise sheets (generated on request), avoiding items seen in 7 days, repeated families
  and a family's last unseen item (`selection_note` counts those still used), interleaved.
  `sealed` = the sealed paper in page order; outside its planned window (computed like
  Today, with `timezone`) it needs `outside_window_ok: true` (else 409 `{reason:
"outside_window"}`); a written sealed paper → 409.
- `POST /mocks/preview` (same body) → `{question_count, estimated_minutes, minutes,
needs_confirmation, open_mock_id?}` with no side effects: no record, no attempts, no item
  data. `minutes` is the time limit `POST /mocks` would set; `estimated_minutes` sums the
  questions' estimates. `needs_confirmation`: a sealed paper outside its window (create
  needs `outside_window_ok`). With an open mock it describes that mock and sets
  `open_mock_id`. 409 as `POST /mocks` (no knowledge, no problems, sealed paper missing or
  written).
- `GET /mocks` → `{mocks:[MockSummary], now, reserved_paper: none|available|open|used}` open
  first. `MockSummary {mock_id, course_id,
kind, delivery, timed, minutes, created_at, started_at?, ends_at?, now, state:
ready|open|finished|submitted, gating, exam_conditions_until?, submitted_at?,
finished_at?, items}`. `gating`: exam conditions hold now (timed or sealed, not closed,
  not past `ends_at` + 2 min); `exam_conditions_until`: when they lift by themselves.
- `GET /mocks/{mid}` → `SetView {kind: mock|sealed|worksheet, mock_id?, worksheet_id?,
course_id, delivery, timed, minutes?, created_at, started_at?, ends_at?, now, state,
gating, exam_conditions_until?, finished_at?, submitted_at?, solutions_opened_before?,
items:[ItemView], attempts:{item_id: attempt_id}, answers:{item_id: Answer},
results?:[AttemptView], summary?, selection_note, worked_example_ids[]}`. `items` and
  `results` share one order. Reads (mock, list, or one of its attempts) submit an expired
  browser mock, complete an interrupted creation or close (frozen drafts and ratings) and
  reschedule missing grades. A damaged mock record → 409 `set_damaged` on gated surfaces.
- `POST /mocks/{mid}/start` → `SetView`: starts a timed paper mock's clock (state `ready`
  until then, so printing costs no exam time). Other mocks start at creation.
- `PUT /mocks/{mid}/answers/{item_id}` multipart: answer fields, `keep_images` (JSON array of
  image URLs from earlier responses) and `images[]` (new files only) → `Answer` whose
  `images` are URLs: the kept refs in order, then one ref per new file in upload order
  (identical files share a blob). A retried `idempotency_key` (per item) changes nothing; a
  `choice` or `ordering` must fit the item (422; partial orderings are dropped at submit).
  Browser only; 409 once submitting or past the deadline; 413 above 8 images, nothing stored.
- `POST /mocks/{mid}/submit` `{confidence?: {item_id: 1..4}}` → `SetView` (browser;
  idempotent). Commits every draft (empty = could not start), rates, reveals, grades.
- `POST /mocks/{mid}/finish` `{confidence?: {item_id: 1..4}}` → `SetView` (paper;
  idempotent). Commits and reveals every item; then self-grade each:
  `POST /mocks/{mid}/items/{item_id}/self-grade` `{criteria_met[], points?}` → `AttemptView`;
  optional `POST /mocks/{mid}/items/{item_id}/photo` multipart `images[]` → `AttemptView`
  (background model grade after the self-grade, else 409 `self_grade_required`; agreement
  verifies it, disagreement is disputed). 409 `grading_in_progress`; ≤ 8 photos in total.
- `GET /mocks/{mid}/pdf` and `/solutions/pdf` (`?format=html`; see PDFs). Solutions, in
  either format, return 409 `{code: finish_required}` until the set is submitted (browser) or
  finished (paper); the same holds for worksheets.
- `GET /mocks/{mid}/images/{name}` → draft images.
- `summary {items, graded_items, unresolved_items, unresolved_item_ids[], score, max_score,
verified_score, self_graded_score,
by_concept:[{concept_id, title, score, max_score, items, named_errors[]}],
agreement:[{item_id, attempt_id, self_criteria?, model_criteria?, agree?, verified}]}`.
  Model criteria appear only after the self-grade. `unresolved_items` (ids in
  `unresolved_item_ids`) are answers with no settled score (no verified grade, no
  self-grade, not "could not start"): the total is incomplete until they are reviewed.
- Worksheets: `POST /study/today/worksheet` `{course_id?, entry_ids?, timezone?,
delivery?: paper|browser}` (default `paper`) → 201 `SetView` (200 with today's open
  worksheet, whatever its delivery, looked up before the plan is checked). The delivery is
  fixed at creation: `paper` attempts are issued as paper and finished; `browser` attempts
  are ordinary typed attempts answered on screen. One
  `worksheet` attempt per planned problem not yet attempted today and not open elsewhere;
  learn entries print their worked example first (logged as studied). `GET
/study/worksheets?status=open|awaiting_review|all` (default `open`) → `{worksheets:[{
worksheet_id, course_id, plan_date, created_at, finished_at?, items, status:
open|awaiting_review|done}]}`; `awaiting_review` = finished with an item not yet
  self-graded or a correction due. `GET /study/worksheets/{wid}` → `SetView`; `/pdf`,
  `/solutions/pdf`, `/finish`, `/items/{item_id}/self-grade`, `/items/{item_id}/photo`
  as for paper mocks (keys are item ids). A browser worksheet instead autosaves with `PUT
/answers/{item_id}` and hands in with `POST /submit` (as for browser mocks; untimed,
  images under `/images/{name}`); `finish` on it and `answers`/`submit` on a paper
  worksheet are 409. Worksheets never gate. Solution sheets say when a
  question has no reference solution; long questions may break across pages.
- While a mock gates, the tutor, lessons, new practice and pre-commit help for the course
  return 409 `{detail, mock_id}`.

## PDFs

Sheets compile outside the API process (`X-LecturePilot-Renderer: tex`). Without TeX, or when
a sheet cannot be typeset, the same URL returns the print view (`text/html`, renderer `html`
plus `X-LecturePilot-Renderer-Reason`; always with `?format=html`; math as LaTeX source).

## Lessons

- `GET /courses/{cid}/lessons/{concept_id}` → 200 `{concept_id, markdown, generated_at,
sources:[Anchor], item_ids[]}` or 202 `{status: "generating"}`. GET starts generation;
  poll while the body has `status`. A failed generation → 502 `{detail: {code:
"lesson_failed", error}}` until `regenerate`. A stale lesson (new knowledge revision, a
  cited page no longer open, or a check withdrawn, flagged or revised) answers 202 and
  regenerates; a generation overtaken by such a change is not saved.
  409 `{mock_id}` while a mock gates; 409 when no open course page covers the concept.
- `POST /courses/{cid}/lessons/{concept_id}/regenerate` → 202; the next GET answers 202.
- Markdown: `# title`, `## sections`, and after them version-1 fences
  `:::component\n{"version":1,"id","type","title"?,"prompt"?,"data"}\n:::`.
  `mcq_check`, `numeric_answer`, `ordering` and `formula_answer` (free response,
  derivation, explain, recall) take `{item_id}`; `faded_worked_example` `{item_id,
steps?:[{title, text}]}` (a `prompt` when there are no steps); `predict_reveal`
  `{reveal}`; `function_plot` `{expression, tree, parameters}`: the model writes y = f(x)
  in the allowlisted grammar of `plot_expression.py` (`+ - * / ^`, `sin cos tan tanh exp
log sqrt abs max min`, `x pi e` and optional parameters `a b c`). The server parses it
  into `tree` (a number, a name or `[op, ...children]`) and `parameters` holds starting
  values for the parameters it uses; the browser only evaluates the tree. `step_trace`
  `{steps}`. Lesson metadata stores `format`; a lesson in an older format regenerates. Ids hash the type and item (or title), so
  they stay stable across regeneration. Issue inline checks with `mode: "lesson"`: their
  evidence caps at `supported`.

## Tutor

`POST /courses/{cid}/study/tutor/stream` `{message, attempt_id?, concept_id?, history_id?,
assisted?}` → `application/x-ndjson`, one JSON object per line:

`{type: "activity", tool}` (a real tool call), `{type: "delta", text}`, `{type: "canvas",
command: {id, seq, type, payload}}` (a validated canvas command; shapes and tools in
[voice.md](voice.md); text chat never waits for an ack), then `{type: "result", result:
{message, citations:[{material_digest, page, path, excerpt}], history_id}}` (citations:
open pages actually read) or `{type: "error", message}`. Live voice uses the same tools
and history with a stricter, course-wide gate: `/courses/{cid}/study/voice/*`, see [voice.md](voice.md).

Gating (409 `{detail, code?, attempt_id?|mock_id?|worksheet_id?}` before streaming; the
history binding is checked first; a refused request records nothing): any request while a
mock gates; an open set's attempt; an `issued` attempt without `assisted: true` (with it:
`help_opened(tutor)`, once in its `help` list); a committed attempt until rated
(`confidence_required`) and revealed (`reveal_required`). Every other unfinished attempt
on the scope's concepts (the attempt's and `concept_id`'s; the whole course when neither
is sent), set attempts included, gates the same way. `history_id` is bound to its attempt
and concept (409 otherwise); the last 20 turns are replayed. Request order: shared problem
or topic context (after the reveal with reference and criteria), cache point, history, the
learner's answer and named error, the message. Sealed and solution files stay unreadable.

## Worked examples

`GET /courses/{cid}/study/worked-examples/{item_id}?timezone=` → `{item: ItemView,
worked_solution_markdown, criteria[]}` (markdown never empty: the worked solution, else the
reference; neither → 404 `{detail: {code: "no_worked_example"}}` before anything is logged)
for a worked example in today's plan (same inputs as `/study/today`) or an item whose
solution the learner has already seen. Opening it is logged as studied
(`help_opened(solution)` after commit): the item is no longer fresh. 409 while a mock
gates, when it is not planned or seen, or while the item has an open attempt; sealed → 404.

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
verified_passes, unverified_passes, by_concept}, concepts:[ConceptView]}`. Coverage
  fractions are shares of exam weight (0..1). `self_graded` counts full self-marks (against
  the rubric revision answered) that no grade refuted: `passes = verified_passes +
unverified_passes`; unverified ones schedule reviews but earn no mastery credit.
  `by_concept` counts unverified passes.
- `GET /courses/{cid}/study/diagnostics` → `{experimental: true, as_of, log_loss:{fsrs,
elo}, predictions:[{model, attempt_id, ts, key, p, outcome, assisted}],
fsrs_retrievability, elo_theta, elo_b}`. Shadow models only: they never drive the plan.
- `GET /usage` → `{local_date, today, total, by_course, by_stage, unreadable_rows}`, each
  `{calls, input_tokens, output_tokens, total_tokens, cached_input_tokens,
cache_write_input_tokens, estimated_cost_usd, unpriced_calls, unknown_token_calls}`;
  stages `study.{grade,hint,correction,lesson,tutor,voice}` and `ingest.*`.

Tests use fake model seams; `scripts/study_models_smoke.py` is an opt-in live check (not CI).
