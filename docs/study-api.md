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
owner_flags:{not_examined, relevance}, prerequisites[], confusable_with[]}`. `delayed_passes` (0..2)
  counts one-sleep mastery steps; `facets` is the evidence per kind of thinking (`recall,
explain, apply, transfer, discriminate`, `unknown` for attempts graded before facets).
- `PATCH .../concepts/{id}` one of `{title}`, `{not_examined: bool}` (weight 0), `{area_id}`
  (move to a subject area; 404 for an unknown area) and `POST .../concepts/merge` `{into,
from:[ids]}` → the (surviving) `ConceptView`. `ConceptView.area_id` is null until areas exist.
- `GET /courses/{cid}/knowledge/areas` → 200 `{areas:[{id, title, exam_weight, concept_count,
order}]}` or 202 `{status: "generating"}` (GET starts one call over public concept titles and
  summaries; poll). `exam_weight` sums the members' shares; `order` 0 is the heaviest. Areas
  regenerate when a concept has none (new knowledge) or the course language changes, keeping
  owner titles of areas that return and owner moves. 502 `{detail: {code: "areas_failed"}}`
  until the concepts change or `POST .../areas/regenerate` (202). `PATCH .../areas/{id}`
  `{title}` → `AreaView`. 409 `{mock_id}` under exam conditions.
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

- `POST /attempts` `{item_id?, mode?, entry_id?, timezone?, lesson_id?}` → `AttemptView` (201 new, 200
  the open attempt issued the same mode, variant and revision). With `entry_id` the server
  resolves today's entry (same `timezone` as `/study/today`): next item, mode, variant.
  Inline checks include the concept id in `lesson_id`. The server verifies lesson membership
  and saves any steps already shown in a faded example for the grader. A changed check
  returns 409, and an unrelated concept or mode returns 422.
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
worked_help_available, assisted, paper, mock_id?, worksheet_id?, issued_at, committed_at?}`.
  Stages: `issued` → `committed` → `rated` (confidence given, could-not-start, or paper) →
  `revealed` (self-mark outstanding) → `graded` (self-mark done, machine grade pending or
  failed) → `correcting` (one correction expected) → `done`.
- `POST /attempts/{aid}/help` `{level: prompt|cue|sibling_worked_example|worked_step}` →
  `{level, content_markdown, source_item_id?, before_commit, at}`, kept in
  `AttemptView.help`. Before commit it marks the attempt assisted; after commit only
  `sibling_worked_example` and `worked_step` (409 `confidence_required` until rated). 404
  when no spare sibling exists or a first step would give the answer away; 502 model failure.
  After a correction that did not succeed, `AttemptView.worked_help_available` says whether
  the post-commit levels have a sibling to show (both need one).
  Prompt and cue are pitched to the learner (notes, prerequisites whose last evidence failed,
  the item's failed facets) and cached per item revision and that context; a sibling worked
  example prefers one whose criteria check the facets the learner failed (on the topic, and
  after a released grade the facets of this attempt's unmet criteria).
- `POST /attempts/{aid}/answer` multipart: `idempotency_key`, `markdown` (may be empty),
  `could_not_start` (`"true"|"false"`), `choice?`, `numeric?`, `ordering?` (JSON array of
  step ids), `images[]` (complete PNG/JPEG, ≤ 8 × 10 MB; else 415/413) → `AttemptView`. The
  same payload again is a no-op; another → 409 `answer_committed_elsewhere` (a stale tab).
  "Could not start" carries no other field.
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
  failed or missing grade. A rejected grading result (409 during recording) ends the job
  and requires an explicit retry. `POST .../dispute` `{reason?}` → `GradeView` when
  `dispute_allowed` (else 409). A self/model disagreement is already `disputed`.
- `POST /attempts/{aid}/resolve` `{resolution: upheld|voided}` or `{resolution: overturned,
criteria_met[]}` → `GradeView`. An overturn (the learner's own verdict) that credits a
  criterion is shown with `basis: owner` but stays `outcome: unverified`, `verified: false`:
  it schedules practice and is never mastery evidence.
- `POST /attempts/{aid}/correction` JSON `{markdown, choice?}` → `{success,
feedback_markdown}`. One correction when the grade shows an error; a wrong MCQ choice needs
  the right `choice` plus a one-line `markdown` why, repeatable until right. The check sees
  the original answer (all fields and photos) and the missed criteria. If the model check
  fails, the correction is saved with `success: null` (unchecked) and the attempt is done.
- `GET /attempts/{aid}/images/{name}` → `image/png|jpeg` (answer images and paper photos).

## Mocks, worksheets and PDFs

See [study sets](study-sets.md): mock and worksheet lifecycles, browser and paper delivery,
drafts, submission, self-grading and the printable PDFs.

## Lessons

- `GET /courses/{cid}/lessons/{concept_id}` → 200 `{concept_id, markdown, generated_at,
sources:[Anchor], item_ids[]}` or 202 `{status: "generating"}`. GET starts generation;
  poll while the body has `status`. A failed generation → 502 `{detail: {code:
"lesson_failed", error}}` until `regenerate`. A stale lesson (new knowledge revision, a
  cited page no longer open, or a check withdrawn, flagged or revised) answers 202 and
  regenerates; a generation overtaken by such a change is not saved. Before it is saved,
  every lesson is checked against its course pages (`review` tier) and repaired once if
  the check finds a critical problem; a failed check fails the generation.
  409 `{mock_id}` while a mock gates; 409 when no open course page covers the concept.
- `POST /courses/{cid}/lessons/{concept_id}/regenerate` → 202; the next GET answers 202.
  A different rewrite request during generation returns 409.
  Optional body `{request?, remember?}`: what was hard to follow (≤ 240 chars), written into
  this version's prompt (a retry after a failure keeps it); `remember` also saves it as a
  course note. Every lesson prompt carries a learner brief after the cached course excerpts:
  profile background and interests, notes, the evidence state of the topic and of what it
  builds on, verified named errors the learner has seen, and could-not-start counts.
- `GET /courses/{cid}/posters/{concept_id}` → 200 `{concept_id, generated_at, caption,
visual}` or 202 `{status: "generating"}`: one utility-tier call over the concept and its open
  teaching pages (slides, script, notes, formula sheets; never exercises, sealed, solution or
  past-exam pages). `visual.type` ∈
  `function_plot {expression, tree, parameters: {}, x_min, x_max, x_label, y_label}`, `steps
{points:[{x, y}], x_label, y_label}`, `bars {bars:[{label, value}], cumulative}`, `flow
{nodes:[{id, label}], edges:[{from, to, label}], layout: line|cycle|tree}`, `timeline
{events:[{when, label}]}`, `formula {tex}`, `typographic`. Visible text and numbers that copy
  a reference solution or name an answer of the topic's practisable items are rejected (sealed
  items never take part). A poster regenerates when the knowledge revision, the concept's title
  or summary or the course language changes, or a page it used is no longer an open teaching
  page. 502 `{detail: {code: "poster_failed"}}` until then or `POST .../regenerate`; 409
  under exam conditions (also for `regenerate`, area renames and moves); 409 `{detail: {code:
"no_teaching_page"}}` when the concept has no anchor on an open teaching page. The UI shows posters beside teaching only, never before a check.
- Markdown: `# title`, `## sections`, and after them version-1 fences
  `:::component\n{"version":1,"id","type","title"?,"prompt"?,"data"}\n:::`.
  `mcq_check`, `numeric_answer`, `ordering` and `formula_answer` (free response,
  derivation, explain, recall) take `{item_id}`; `faded_worked_example` `{item_id,
steps?:[{title, text}]}` (a `prompt` when there are no steps); `predict_reveal`
  `{reveal}`; `explainer` `{explainer, insight}` (title and prompt required): an interactive
  visual (`explainer.py`) with `x_label, y_label, x_min, x_max, y_min?, y_max?`, up to four
  `parameters [{name, label, min, max, step, value}]`, one to six `layers [{kind, label, tree,
lower_tree?, upper_tree?, count_tree?, batch_tree?}]` (`curve stems area samples series
intervals marker level`) and up to four `readouts [{label, tree}]`. The model writes
  expressions in the grammar of `plot_expression.py` (with `floor ceil round sign step gamma
lgamma fact choose erf norm_cdf norm_inv t_cdf t_inv`); the server parses each into a
  `tree` with the names its role allows, checks it is finite at the starting values and never
  sends the text. Explainers record no evidence. `step_trace` `{steps}`. Lesson metadata stores `format`; a lesson in an older format regenerates. Ids hash the type and item (or title), so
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
learner's part, the message. The learner's part: after the reveal their answer, help used,
confidence, missed / unclear / unshown criteria, named error (flagged while unsettled) and
correction outcome; then the learner brief for the topic (the concept, else the attempt's
first concept: notes, evidence states of the topic and its prerequisites, recent verified
errors), or only the notes for an unscoped chat. Sealed and solution files stay unreadable.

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
verified_passes, unverified_passes, by_concept}, delayed:{checked, passed, answer_seconds}, concepts:[ConceptView]}`.
  `delayed` counts timed, verified, fresh unaided attempts after an overnight gap, once
  per answer. Shared exam and worksheet timers are excluded. Coverage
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
  stages `study.{grade,hint,correction,lesson,lesson-review,lesson-repair,tutor,voice}` and `ingest.*`.

Tests use fake model seams; `scripts/study_models_smoke.py` is an opt-in live check (not CI).
