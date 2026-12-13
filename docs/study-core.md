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
sealed material until the sealed mock is taken). Tests check distinctive strings across all
learner-visible payloads, prompts of other items, asset URLs and tool outputs.

## 2. Records (Pydantic, strict, versioned)

- `Course {id, title, language, exam_date?, exam_time?, daily_minutes?, exam_notes}`
- `Material {path, digest, kind, role ∈ slides|script|notes|exercise_sheet|solution|past_exam|past_exam_solution|formula_sheet|other, role_source ∈ model|owner, pairs_with?, sealed, page_count, pages_extracted, status, error?}`
- `Concept {id, title, summary, kind ∈ fact|concept|procedure|problem_type, anchors[], prerequisites[], confusable_with[], exam_weight, weight_basis ∈ past_exam_points|exercise_frequency|source_emphasis|unknown, owner_flags}`
- `Item {id, revision, family_id, concept_ids[], form ∈ free_response|derivation|numeric|mcq|ordering|recall|explain, origin ∈ past_exam|exercise_sheet|generated, difficulty_hint?, points?, est_minutes, stem (visible), subparts[], anchors[], private: {reference?, criteria[{id, text, points}], criteria_source ∈ reference|generated, worked_solution?, mcq_key?, option_explanations?, numeric_answer?, tolerance?}, status ∈ active|flagged|quarantined|sealed}`
- Events (each with `event_id`, `ts`, `course_id`, `item_id?`, `item_revision?`, `session_id`):
  `item_issued{mode: placement|new|review|probe|mixed|mock|sealed_mock}`,
  `help_opened{level: prompt|cue|sibling_worked_example|worked_step|tutor|solution, before_commit}`,
  `answer_committed{attempt_id, answer_ref, could_not_start, elapsed_s}` (idempotent on attempt_id + payload digest),
  `confidence_rated{attempt_id, confidence 1..4}` (after commit, before feedback),
  `reference_revealed{attempt_id}`,
  `self_marked{attempt_id, criteria_met[]}`,
  `graded{attempt_id, grader ∈ deterministic|model|owner, model?, criteria_verdicts[{id, met, quote?}], named_error?, error_severity?, correction_hint?, score, uncertain}`,
  `grade_disputed{attempt_id}` / `grade_resolved{attempt_id, resolution}`,
  `correction_submitted{attempt_id, success?}`, `item_flagged{reason}`,
  `plan_overridden{...}`, `session_started/ended`.

## 3. Learner model = pure `replay(events, knowledge revision, now) -> LearnerState`

Per criterion and per concept, evidence states (the ONLY source of mastery labels):
`untested → needs_work → supported (success with help) → independent_once → demonstrated_after_delay`
(≥2 fresh unaided passes on distinct items, ≥24 h apart, ≥1 applied/exam-style) → `relearning`
after a later verified unaided failure (prior successes preserved in history).

Rules: a pass needs a grade that is not `uncertain` and not disputed (owner/model disagreement
flags a dispute; resolution is explicit and recorded). Help opened before commit makes the
attempt assisted: it can reach `supported`, never independent credit. A hint tomorrow neither
erases nor promotes yesterday's pass. Repeating the same item never gives independent credit.
Self-marks schedule practice and are shown with provenance. "I know this" never counts.

Shadow models (computed in replay, shown in a Diagnostics view, logged as predictions vs
outcomes; they do NOT drive scheduling or labels until validated on the owner's data): FSRS
retrievability per item family (py-fsrs/ts-fsrs default params), Elo θ per concept and b per item.

Derived views: calibration counts by confidence level ("2 of 4 high-confidence answers earned
full credit"), offloading counts ("opened solution/worked step before attempting: n"),
error log (named errors with links), coverage by exam weight (observed, no readiness band).

## 4. Planner = pure `plan(state, knowledge, courses, now, budget) -> Plan`

- Global daily minutes split across courses by urgency (days to exam) × uncovered exam weight;
  show the split and allow override.
- Order inside a course: (1) resume an open attempt; (2) due items; (3) new/unseen work;
  alternate due and important unseen work so neither starves; include correction time in
  estimates; surface displaced work and uncovered topics explicitly (triage message).
- Due rules (heuristics, labelled as such): failure or high-confidence error → next day;
  low-confidence correct (esp. MCQ) → revisit without choices; success → next check after
  `max(1 day, round(0.2 × days remaining))` (near-uniform, Cepeda short-horizon ratio, no
  expansion per Latimier 2021); a fresh sibling preferred over the same item; every concept
  with any pass gets one retrieval in [exam−3d, exam−1d] when time allows; never schedule past
  the exam — clip to the last study day and record the actual gap.
- New work priority: `exam_weight × (1 − evidence) × prerequisites_ready`; two failures on a
  concept → one prerequisite probe item at a time before more teaching.
- Interleaving: reviews mix confusable concepts without revealing which method applies; first
  acquisition of a concept stays blocked (worked example → attempt).
- Phase share: mixed exam-style items rise as the exam approaches; endgame (last ~20% of the
  runway): timed mock from past-exam blueprint, error-log review, sealed paper 3–5 days
  before the exam under exam conditions, light final review.
- Placement: optional short diagnostic (one unaided item per high-weight concept, confidence
  after) to seed states and prime content (pretesting effect).

## 5. Ingestion workflows (background, resumable, per-file status, structured calls, no tools)

1. Upload: digest, dedupe, safe paths; never prune uploads.
2. FULL extraction per page (PyMuPDF text + rendered page image; Office/TeX via the isolated
   services → PDF → same; images as pages; md/txt/ipynb as text). Record pages_extracted vs
   page_count; never infer absence from a sample.
3. Role + pairing per file (one call; owner override). Sealing: before ANY other model call,
   reserve sealed papers: if ≥2 past exams, seal the most recent (owner can change); if 1, ask.
   Sealed material and its solutions are excluded from every model call, search, lesson and
   tutor tool until the sealed mock.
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
photo; "I can't start") → commit → confidence 1–4 → reveal reference as a criterion checklist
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
