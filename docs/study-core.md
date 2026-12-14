# Study core design

Design for the standalone exam tutor, synthesised on 2026-12-13 from two independent
proposals (GPT-6.3, Opus), their cross-reviews and the 2026-12-13 research notes in
[research/](research/). Implementation status is tracked in commits; this file states intent.

## 1. Storage image

```txt
.lecturepilot/
  settings.json                          # timezone, global daily minutes, provider prefs
  courses/<course-id>/
    course.json                          # title, language, exam_date, exam_time?, daily_minutes?, exam_notes
    source/{uploads/, normalized/}       # immutable blobs by digest + normalized outputs
    knowledge/
      materials.json                     # per file: digest, role, pairs_with, sealed, page_count, coverage, status
      pages/<digest>/<n>.{txt,png}       # FULL per-page extraction (no sampling)
      concepts.json                      # concept graph (versioned)
      items/<item-id>.json               # visible stem + PRIVATE reference/criteria/worked solution
      revision.json
    lessons/<concept-id>.md              # learner-owned canvas Markdown, generated on demand
  users/<user-key>/courses/<course-id>/study/
    events.jsonl                         # append-only, the single source of learner truth
    answers/<attempt-id>/{answer.md, *.png}
```

Private item fields never leave the server before the learner commits an answer (and never for
sealed material until the sealed mock starts). Tests check distinctive strings across all
learner-visible payloads, prompts of other items, asset URLs and tool outputs.

Event log durability: reads and appends hold one lock. The committed boundary is the last
newline; an append writes one complete line after it, fsyncs (and syncs the directory for a
new file) before acknowledging, and rolls a failed write or sync back to the boundary so a
retry writes again. A retry recognised as a duplicate is synced before it is acknowledged.
Bytes after the boundary come only from an append that was never acknowledged; reads ignore
them and the next append removes them. A malformed newline-terminated line is a hard error.
Non-finite numbers are rejected and every line must parse back to the same event before it is
written.

## 2. Records (Pydantic, strict, versioned)

- `Course {id, title, language, exam_date?, exam_time?, daily_minutes?, exam_notes}`
- `Material {path, digest, kind, role ∈ slides|script|notes|exercise_sheet|solution|past_exam|past_exam_solution|formula_sheet|other, role_source ∈ model|owner, pairs_with?, sealed, page_count, pages_extracted, status, error?}`
  (`ready` requires `pages_extracted == page_count`; a paper and its `pairs_with` partner are
  sealed together, and a snapshot rejects an unsealed item or any concept anchored to a sealed
  material)
- `Concept {id, title, summary, kind ∈ fact|concept|procedure|problem_type, anchors[], prerequisites[], confusable_with[], exam_weight, weight_basis ∈ past_exam_points|exercise_frequency|source_emphasis|unknown, owner_flags}`
- `Item {id, revision, family_id, concept_ids[], form ∈ free_response|derivation|numeric|mcq|ordering|recall|explain, origin ∈ past_exam|exercise_sheet|generated, difficulty_hint?, points?, est_minutes, stem (visible), subparts[], anchors[], private: {reference?, criteria[{id, text, points}], criteria_source ∈ reference|generated, worked_solution?, mcq_key?, option_explanations?, numeric_answer?, tolerance?, step_order?}, status ∈ active|flagged|quarantined|sealed}`
- Events (each with `event_id`, `ts`, `course_id`, `item_id?`, `item_revision?`, `session_id`):
  `item_issued{attempt_id, mode: placement|new|review|probe|mixed|lesson|worksheet|mock|sealed_mock, variant: standard|without_choices, mock_id?, worksheet_id?, paper, entry_mode?}` (`entry_mode`: a set item's plan entry mode)
  (`lesson` practice beside visible teaching is assisted: `supported` at most; `worksheet` is
  today's set on paper and hides the method like review; set attempts name their set, `paper`
  marks a printed one),
  `help_opened{level: prompt|cue|sibling_worked_example|worked_step|tutor|solution, before_commit, attempt_id?, source_item_id?}`
  (a sibling worked example names its source),
  `answer_committed{attempt_id, answer_ref, answer_sha256?, could_not_start, elapsed_s}` (idempotent on attempt_id + payload digest; `answer_sha256` names the immutable answer bytes),
  `confidence_rated{attempt_id, confidence 1..4}` (after commit, before feedback),
  `reference_revealed{attempt_id}`,
  `self_marked{attempt_id, criteria_met[]}`, `self_mark_skipped{attempt_id}` (never on paper),
  `graded{attempt_id, grader ∈ deterministic|model|owner, model?, criteria_verdicts[{id, met, outcome?, basis?, quote?, region?}], named_error?, error_severity? ∈ minor|major|conceptual, correction_hint?, score, uncertain}`,
  `grade_disputed{attempt_id}` / `grade_resolved{attempt_id, resolution}`,
  `correction_submitted{attempt_id, success?}`, `item_flagged{reason}`,
  `plan_overridden{set_course_minutes | deprioritise | reprioritise | set_relevance}` (`skip_placement` replays
  as a legacy end of placement), `session_started/ended`.
- A model grade stays withheld (the `published` projection) until the learner self-marks or
  skips. A certain deterministic grade is released at once and the attempt needs no self-mark
  (`AttemptRecord.keyed`); paper attempts require photos and a self-mark before grading.
- Write-time binding (`event_rules.py`, under the log lock): a commit, grade, rating, dispute,
  resolution, correction or reveal must name an issued attempt for the same item and revision;
  post-commit events need the commit; help's `before_commit` must match the log and help on an
  item with an open attempt must name it; a second issue of an item with an open attempt is
  rejected (resume it). Duplicates must agree on both the event id and the attempt.

## 3. Learner model = pure `replay(events, knowledge revision, now) -> LearnerState`

Per criterion and per concept, evidence states (the ONLY source of mastery labels):
`untested → needs_work → supported (success with help) → independent_once → demonstrated_after_delay`
(two one-sleep mastery steps, below) → `relearning` after a later verified unaided failure
(prior successes preserved in history).

One-sleep rule (`evidence.after_sleep`): a step counts only on a later study day **and** at
least 12 h after the previous step. Each commit records its study day and zone
(`answer_committed.study_day`), so a later zone change never moves past work; plans use the
settings zone only, so a 23 h next-morning pass
counts and same-day repeats never do. The epoch starts at the first observation or the last
unaided failure. Step 1 is a fresh unaided pass one sleep after that start; step 2 is a pass on
a distinct item one sleep after step 1, with at least one of the two applied/exam-style
(`demonstrated_after_delay`). `delayed_passes` (0..2) and `step_at` are kept per track.

Credit only what was tested (`credit.py`): each criterion credits its mapped concept (else all
the item's concepts) under its facet (`recall, explain, apply, transfer, discriminate`). A
group passes when all its required criteria are met, fails when any is unmet, and gives no
observation while one is `unclear`; a required criterion the task never asked for
(`not_elicited`) drops out of the decision. Concept and (concept, facet) tracks run
the same state machine; attempts graded before rubrics were bound replay as facet `unknown`.

Rules: a pass needs a grade that is not `uncertain` and not disputed (owner/model disagreement
flags a dispute; resolution is explicit and recorded). Help opened before commit makes the
attempt assisted: it can reach `supported`, never independent credit. A hint tomorrow neither
erases nor promotes yesterday's pass. Repeating the same item never gives independent credit.
Self-marks schedule practice and are shown with provenance. "I know this" never counts, nor
does the learner's own overturn or owner grade without a machine grade ("owner judgement
only": shown and scheduled, never credited).

Replay order and binding: events are ordered by timestamp, then log order, and that position
(`seq`) decides every comparison (commit order, exposure before commit, dispute after
resolution, evidence order); equal timestamps never fall back to ids. An attempt is bound to
the item, revision, mode and variant it was issued with. A commit without an issue, or for
another item, stays `unverified` (no credit, no failure); events naming another item are
ignored. Help timing comes from the log, not the client flag: any help on an item before a
commit of that item, from any tab or attempt, makes the commit assisted; help after a commit
starts feedback (confidence is then closed). Attempts on a sealed item outside the sealed mock
earn nothing.

Adjudication folds each attempt's grading events in order. A grade counts only if it is
certain and covers exactly the rubric; a deterministic grade cannot grade an MCQ issued
without choices (that variant is graded by rubric). The latest machine grade supersedes
earlier ones and an owner grade outranks it. Disagreement between the machine grade, the
owner side (owner grade, else self-mark) and any earlier resolution is a sticky dispute that
only `grade_resolved` clears. A resolution needs something to adjudicate (dispute, uncertain
or invalid grade): `upheld` needs a valid machine grade, `overturned` a verdict within the
rubric; a later disagreeing regrade, or any regrade after a void, reopens the dispute.
Feedback from overturned or superseded grades is kept as `superseded_errors` (audit), not as
a current named error. Each attempt records its `verdict_timeline` (when each outcome became
known). Criterion tracks are keyed by (family id, criterion id); criterion ids are stable
across revisions of a family's items, and a criterion whose meaning changes needs a new id.

Shadow models (computed in replay, shown in a Diagnostics view, logged as predictions vs
outcomes; they do NOT drive scheduling or labels until validated on the owner's data): FSRS
retrievability per item family (py-fsrs/ts-fsrs default params), Elo θ per concept and b per item.
Predictions are prefix-honest: each probability uses only verdicts known before that attempt's
commit (verdict timeline); late grades act on later predictions, a later dispute reverses an
Elo update going forward, and eventual labels are joined separately. The target is an unaided
full-credit answer; assisted attempts are flagged. Elo b is descriptive (fresh-only attempts
never reuse an item's b).

Derived views: calibration counts by confidence level ("2 of 4 high-confidence answers earned
full credit"), offloading counts ("opened solution/worked step before attempting: n"),
error log (named errors with links), coverage by exam weight (observed, no readiness band).

## 4. Planner = pure `plan(state, knowledge, courses, now, budget) -> Plan`

- Time per course, no global budget: each course gets its own minutes, from a pin (override
  or the course's `daily_minutes`), else the learned pace (median minutes of the last 14 study
  days, ≥ 3 days, used only above the default), else the settings default. Courses are ordered
  by urgency (1 / days to the exam, else to finishing at the learner's pace). The engine
  subtracts work already committed today (measured time) from the course's minutes; open
  attempts are funded first, and those beyond the minutes are listed as `pending`. Work past
  the minutes goes to the keep-going list (`more`). A state replayed past the planning instant
  is rejected.
- Order inside a course: (1) resume an open attempt; (2) due items; (3) new/unseen work;
  alternate due and important unseen work so neither starves (queue deficits count the last
  week of committed work; overdue days age a review's priority); include correction time in
  estimates; surface displaced work and uncovered topics explicitly (triage message).
- Item reservation (one policy for every queue): items planned today and items with an open
  attempt are never reused; a family's last fresh item is kept for its delayed check, so worked
  examples, mixed work and mocks never take it. Worked examples prefer an already exposed
  solution, else a fresh item whose family keeps another, else the lesson page comes first.
  Reviews must cover the concepts they were scheduled for (falling back to a fresh item of
  another family of the same concepts), and a same-day rehearsal accepts only a fresh item.
  Attempts on withdrawn (flagged) items carry no evidence: a concept with only withdrawn
  history is new work again.
- Due rules (heuristics, labelled as such): failure or high-confidence error → next day;
  unverified, disputed or assisted results → next day (only an unaided self-mark that is the
  sole verdict and ticks exactly the rubric gets the success gap);
  low-confidence correct (esp. MCQ, also when assisted) → revisit without choices (the issued
  variant is persisted and resumes keep it); success → the next check by phase (see Pace); a
  fresh sibling preferred over the same item, and among equally authentic ones the item that
  checks the learner's weak facets (`needs_work`/`relearning` facet tracks) and failed
  criteria (mixed work breaks ties the same way); every concept
  with any pass gets one retrieval in [exam−3d, exam−1d] when time allows; never schedule past
  the exam — clip to the last study day and record the actual gap (never past it).
- New work: core first (study-today.md), then `weight × (1 − evidence) × prereqs ready`; two failures on a
  concept → one prerequisite probe item at a time before more teaching. A probe is bound to
  the failure streak (failures since the last pass) and the concept's prerequisites: a probe
  attempt on one of them after the streak began covers it until a pass. One probe per day holds
  the reviews it serves; other waiting concepts are held with a queued message; a missing
  probe problem is reported and holds nothing; a displaced probe says so.
- Interleaving: reviews mix confusable concepts without revealing which method applies; first
  acquisition of a concept stays blocked (worked example → attempt).
- Phase share: mixed exam-style items rise as the exam approaches; endgame (last ~20% of the
  runway): timed mock from past-exam blueprint (20–90 min of timed work, review time on top;
  the reason says when no past-exam item was available and how much exam weight it covers),
  error-log review only in leftover minutes for errors not solved since (a later miss keeps
  them), sealed paper 3–5
  days before the exam under exam conditions, light final review (new work capped at 20% of
  the last day, no mixed share).
- Sealed paper: the sealed items anchored to one sealed material, in page order. It starts with
  its first sealed-mock issue and is complete when every unflagged item has a sealed-mock
  attempt; a started paper resumes only outstanding items, flagged ones are left out with a
  message, and the paper preempts optional placement in its window.
- Placement (`plan_placement.py`): a system-bounded diagnostic, never a learner decision. At
  most 8 probes and 20 minutes (reserved at issue, from plan entries only), short recall forms only (≤ 6 min, never long past-paper
  tasks), one unaided item per core or above-median concept, core first, each in teaching
  order (foundations first), easiest items first, keeping a fresh sibling in the family. It alternates with acquisition, stops after 3 misses in a row
  and ends once other work was committed on an earlier day. Only a fresh, unaided, verified
  pass tests a topic out; an assisted or repeated pass, or any miss, still gets its lesson.
  Teaching counts as done after an attempt planned as `new`, `lesson`, `review` or `mixed`
  (`plan_new_work.TAUGHT_MODES`); worksheet items answer as the entry they were planned for.
- Pace (`plan_pace.py`, `plan_gaps.py`; heuristics, labelled as such). Every date is a
  latest-by date; a check may be pulled forward into spare minutes once its earliest moment
  (one sleep, `next_sleep`) holds, and is held with a message before that.
  - Mastery phase: step 1 the next day; step 2 one day later (two when the gap multiplier is
    ≥ 1.5), counted from the concept's last step. A fast learner can master on day 2.
  - Maintenance phase (after mastery): gap `max(1, round(0.2 × horizon × multiplier))` days,
    earliest at half the gap. Horizon = days to the exam, else the learner's finish pace plus
    30 days of retention. No fixed 30/60-day horizons.
  - Gap multiplier `clamp(2^(learner + concept), 0.5, 2)` from one-sleep checks (+1 confident
    pass, −0.5 slow or low-confidence pass, −2 miss; learner rate 0.5 × mean of the last 20,
    concept rate 0.5 × mean of its last 5). Time factor: median measured/estimated time over
    the last 30 timed attempts (≥ 5), clamped to [0.5, 2], scales every estimate.
  - One check per concept per day (except the exam-eve rehearsal); mixed work skips concepts
    touched today. Overdue reviews may take at most half the minutes (the most urgent is
    always kept); the rest move to `more`.
  - Re-entry (`plan_reentry.py`): after ≥ 3 missed study days, a short uncued recall of the 3
    most decayed passed concepts (weight × days since the last pass before today) comes first.
  - Deadline risk (`plan_risk.py`): when open work exceeds the minutes left before the exam, one
    proposal: more minutes per day (≤ 60, in steps of 5) or set aside the lowest-priority
    topics (never the top one). Shortfall messages use the observed pace.
  - Learner-facing text is `PlanNote {code, params}` (`docs/study-plan-codes.md`).

Issued items reach the learner only through `item_views.issue_view` (mode and variant from
the attempt): a sealed item only in a sealed mock; review, mixed and mock views carry no
concept ids or anchors; a without-choices MCQ carries no choices. Ingestion must assign item
ids that do not name the method, since the item id stays in the payload.

## 5. Ingestion workflows (background, resumable, per-file status, structured calls, no tools)

1. Upload: digest, dedupe, safe paths; never prune uploads.
2. FULL extraction per page (PyMuPDF text + rendered page image; Office/TeX via the isolated
   services → PDF → same; images as pages; md/txt/ipynb as text). Record pages_extracted vs
   page_count; never infer absence from a sample.
3. Role + pairing per file (one call; owner override). Sealing: before ANY other model call,
   reserve sealed papers: if ≥2 past exams, seal the most recent (owner can change); if 1, ask.
   A sealed paper (or a single exam awaiting the seal decision) and its solution reach a model
   only in isolated extraction calls (that paper, its solution, the concept list for tagging);
   they and anything derived from them stay out of every other model call, search, lessons,
   the tutor, exam weights and planner priorities until the sealed mock starts.
4. Item extraction per sheet/exam (+ paired solution) over page ranges with page images
   (vision) + text: stem verbatim (LaTeX), subparts, points, anchors, reference solution
   verbatim, criteria (idea units) from the reference; generated criteria marked as such.
   Coverage check: every page → items or explicit "no item" reason.
5. Concept graph from teaching material (chunked full text): candidates with anchors → merge →
   prerequisites (deterministic DAG + anchor validation, disputed edges quarantined) →
   confusable pairs → tag items to concepts → exam weight with basis (past-exam points
   normalised per paper; else exercise frequency; else source emphasis; else unknown).
6. Generated items only to fill gaps (<2 authentic items per concept or no applied item):
   grounded in anchored excerpts, reference + criteria, deterministic checks (anchors, points,
   MCQ single key, numeric parses), one critic call, at most one repair; failures hidden.
7. Cost/time meter for ingestion; one owner spot-check screen (flag/rename/merge concepts,
   change roles, flag items).

## 6. Item card loop (typed UI components, server-graded)

stem (no method-revealing title in mixed review) → answer (typed Markdown+math, handwriting,
photo; "I don't know" shows the solution, no confidence, next-day retry) → commit → confidence 1–4 → reveal reference as a criterion checklist
→ owner ticks criteria while the grader runs (deterministic for MCQ/numeric; one rubric call
with per-criterion verdicts, evidence quotes, a NAMED error with severity and one correction
instruction; mid-band or disagreement → uncertain/disputed, no credit) → one revision of the
first faulty step → if stuck: worked step on a sibling (prefer AUTHENTIC sibling solution)
→ fresh sibling scheduled later. MCQ: commit before reveal (no click-to-submit), per-option
explanations, correct a chosen distractor before moving on. Help before commit = hint ladder
(prompt → cue → sibling worked example → worked step), recorded as assisted.

## 7. Teaching

Worked-example-first for untested concepts (Barbieri 2023), faded once `independent_once`
(expertise reversal). Lesson page per concept generated on demand from anchored excerpts
(canvas Markdown): optional prediction question, explanation, worked example (authentic sibling
preferred), faded version, at most one "why this step?" prompt at the principle. No productive
failure by default under exam pressure. Typed components: mcq_check, numeric/formula answer,
ordering (derivation/proof steps), predict→reveal, function plot with real parameters, step
trace. Free-form sandboxed explorables later, never graded.

One structured call without tools sees the concept, up to six open pages anchoring it (never
sealed, solution or past-exam pages) and the public fields of up to six candidate checks:
active, non-past-exam items of the concept, generated first, never a family's last unseen item.
The backend rejects components with the wrong item form, a check used twice, sources that were
not supplied, fences, HTML or external links in prose, and any copied reference line (or, for
embedded checks, the numeric answer or MCQ key text). A saved lesson is current only while the
knowledge revision, the open sources' digests and its checks' item revisions are unchanged.

## 8. Tutor

Rebound to the current item/lesson; tools: read/grep over course pages (non-sealed) and
lessons, `remember`. Attempt-gated: full use after commit; before commit only as declared
assisted help (recorded). Policy: ask for one revision of the faulty step, then give a worked
step immediately if stuck; address the specific named error rather than repeating Socratic
questions; never reveal the full solution of the current unattempted item.

## 9. Surfaces

Home (courses, exam countdowns, today's split) · Today (session runner) · Map (concepts by
state/weight/evidence, prerequisite graph) · Materials (roles, sealing, coverage, flagged items)
· Lessons · Exam (timed mock, sealed paper) · Progress (observed counts, calibration counts,
offloading counts, error log, uncovered topics) · Diagnostics (shadow model predictions).

## 10. Evaluation (no experiments that cost the owner marks)

Sealed paper vs observed evidence; owner blind-grades a random sample of graded attempts weekly
(agreement, false passes); ingestion coverage/defect/cost metrics; shadow-model log loss vs
outcomes; calibration counts over time.
