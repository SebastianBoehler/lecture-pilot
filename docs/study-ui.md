# Study UI integration

The standalone client lives in `apps/web/src/study/`. All HTTP paths below use the shared
`/api` prefix. Course study paths start at `/courses/{cid}/study`. See `types.ts` for plans,
knowledge and reports, and `attemptTypes.ts` for attempts, grades and exams. These are client
projections. The server owns scheduling, permissions, time limits and evidence.

## Navigation and personal data

- Home shows Today alongside the course directory. Unknown paths and missing courses
  offer an explicit return to the directory. Read failures offer retry.
- Profile edits the tutor's examples and manages saved notes. Saving preserves prior
  preferences without asking learners to choose a study strategy. Privacy links to
  the profile and course directory. Keep destructive settings separate from Save.

## Courses and materials

- `shared/courseApi.ts` reads `GET /courses` as an array of course records or
  `{id, error}`. A damaged record shows an error alongside the usable courses.
- `POST /courses/{cid}/materials` repeats multipart `files` with relative paths. The response
  has `files`, `supported_uploads` and `results[{path, status, unchanged, error?}]`. Match each
  file by path. Group allowed suffixes by the server’s per-file byte limit.
  Status is `uploaded`, `ignored` or `rejected`. An uploaded file with
  `unchanged: true` has its own label. A missing result is an error.
- Under `/courses/{cid}/knowledge`, `status` and `ingest` supply
  `state, stale, error, seal_decision_pending, steps[{name,state,done,total,error?}], files, counts, cost_usd_estimate, warnings`.
  Join uploaded and processed files by full path. Search original paths or display names,
  filter by role or issues, and expand one row to edit it. Number opaque files continuously within each role before filtering.
  Use server `stale` after any file or classification change. Check storage failures before
  offering Today. Show one current activity and omit percentages for unknown or zero totals.
  Preparation always starts explicitly. Reserved papers and their solutions stay out of
  everyday practice. Confirm release even for an undecided paper.
  Counts include `concepts, items_authentic, items_generated, items_hidden`. Material rows
  carry `path, kind, role, role_source, pairs_with, sealed, seal_decision_pending, page_count,
pages_extracted, status, error`. PATCH one of `role`, `pairs_with` or `sealed` at a time.
  Unsealing requires confirmation. A null `role` or `role_source` means unclassified.
  Only ready, classified files allow role edits. A null step `total` gives indeterminate
  progress. Poll only while running. On `state: "interrupted"`, **Retry** posts to `ingest`.
- `concepts` supplies `concepts[]` and `edges[{from,to,kind}]`. Concepts carry
  `id, title, summary, kind, exam_weight, weight_basis, evidence_state, counts, last_attempt_at,
next_due_at, item_count, has_lesson, owner_flags.not_examined`. Weights are fractions.
  Counts include `attempts, unaided_passes, failures, self_graded_passes`. Rename and
  exclusion use PATCH. Merge posts `{into,from[]}`. Both return the surviving concept.
- `items?concept_id=` returns `items[{item,status,reserved,origin,form,est_minutes,evidence_state}]`.
  Reserved items hide their stem until practice. Flagging posts `{reason}` to the item's
  `flag` route. Graph layout loads ELK in a worker only when the graph opens. Arrows mark
  prerequisites and dashed lines mark confusable concepts. The graph follows the selected
  topic and its direct neighbours. Search covers all groups, even beyond the displayed ten.
  Lessons put ready lessons first. Only the explicit lesson action opens the generation route.

## Today

- `GET /study/today?timezone=&locale=` uses the browser's IANA zone and the UI language.
  The plan supplies `date, generated_at, timezone, daily_minutes, total_minutes, allocations,
courses`. Each course supplies `course_id, title, ready, exam_date, days_remaining, phase,
minutes, planned_minutes, spent_today_minutes, entries, pending, messages, displaced,
uncovered`. An unbuilt course can have null `phase` and `days_remaining`. Its messages
  follow the requested locale. The projection uses `uncovered[{concept_id,title,exam_weight}]`
  and `displaced[{entry,reason}]`. Both plan and concept `exam_weight` are fractions
  of the course total (0..1), formatted as percentages.
- Entries carry `entry_id, kind, mode, label, public_reason, hide_method_title, variant,
item_ids, item_id, attempt_ids, concept_ids, worked_example_item_id, est_minutes, due_on,
overdue_days`. Show the public label and reason. Hidden entries also suppress the raw
  displacement reason. The server must make both public strings neutral.
- A set resume carries `mock_id` or `worksheet_id`. Today groups these entries by set.
  Only the set can commit its answers. An issued attempt in a set offers **Resume**.
  The client never issues `mock`, `sealed_mock` or `worksheet` via the practice endpoint.
- An ordinary `resume` opens the existing attempt by ID. Its optional `stage` gives the
  next step. `rate_confidence`, `reveal`, `self_mark` and `correct` show **Continue** with
  the action to take. `lesson` opens its concept. `mock` and `sealed_mock`
  open exam setup. For `learn, review, probe, placement, mixed, error_review`, the server
  projects the first unattempted member of `item_ids` as `item_id`. Send
  `{entry_id,item_id,mode,timezone}` to `attempts`. The server binds the variant. An error review with
  no issue mode opens its original attempts. If assigned, first fetch
  `worked-examples/{id}?timezone=` for `{item,worked_solution_markdown}`. A successful
  read counts as study. On 404 `no_worked_example`, show that the example is unavailable
  and let the learner start the assigned problem. Other errors offer a retry.
- On 409 `attempt_open_elsewhere` from `POST attempts`, Today, the item bank and lesson
  checks use `mode` to explain the conflict and link directly to `attempt_id`.
- Global edits PUT `{daily_minutes,timezone}` to `/study/settings`. A new course can set an
  initial `daily_minutes` pin. Subsequent changes post `{kind:"set_course_minutes",value}`
  to the course's `overrides`. Skipping placement posts `{kind:"skip_placement"}`.

## Attempts, lessons and tutor

- An item carries `id, revision, family_id, concept_ids, form, origin, points, est_minutes,
stem, subparts[{label,stem,points?}], choices[{id,text}], anchors, variant, ordering_steps`.
  Numeric and multiple-choice forms also accept optional working and photos.
  Only after reveal show attempt anchors and tutor citations.
  Ordering uses shuffled `ordering_steps[{id,text}]` with opaque IDs. A move or **Keep this
  order** records a response. An MCQ with `without_choices` uses free response.
- `GET attempts/{aid}` restores `attempt_id, course_id, stage, mode, variant, item, assisted,
paper, mock_id, worksheet_id, help_used, help, answer, confidence, reveal, self_mark,
criteria_met, grade, correction_allowed, correction`. Nullable values can be absent.
  Browser drafts use `study:` plus the attempt API path. Text and ink strokes use local
  storage. IndexedDB stores photos. A committed attempt clears the local draft even when
  another tab committed it. Attach or clear ink first.
- Under the attempt, `help` takes `{level}`. The server persists
  `{level,content_markdown,source_item_id?,before_commit,at?}`. Pre-commit help requires
  consent and counts as assisted. A failed correction offers post-commit worked help.
- `answer` takes multipart `idempotency_key` (attempt ID), `markdown`, `could_not_start`,
  optional `choice`, `numeric`, JSON `ordering` and repeated `images[]` (JPEG or PNG).
  Saved answers use API-relative `images` URLs. The ordinary flow goes from `issued` to
  `committed`, then `confidence` takes `{confidence: 1..4}` before `rated`. A confirmed
  inability to start goes directly to `rated`. A 409 `confidence_required` on reveal or
  help restores the confidence step and hides feedback.
- `reveal` returns the attempt with `reference_markdown, worked_solution_markdown,
criteria[{id,text,points}], criteria_source, option_explanations, correct_choice, correct_choice_text,
numeric_answer, ordering_solution` in its reveal object. The UI uses `self_mark` for
  gating across `revealed, graded, correcting, done`. Only `saved` or `skipped` exposes
  feedback. POST `self-mark` with `{criteria_met}`. Only non-paper items allow `{skip:true}`.
- `grade` carries `status, grader, withheld, verdicts[{criterion_id,met,quote?}], score,
max_score, named_error, error_severity, correction_hint, uncertain, disputed, verified,
outcome, error, dispute_allowed`. Only `dispute_allowed: true` offers **Dispute grade**.
  Severity is `minor|major|conceptual`. Poll `pending`, retry `failed` via
  `regrade`. With `withheld: true`, display **Grade withheld** without any grade, error,
  correction or verdict. Set totals and concept scores wait for all marks. After grading,
  refetch the attempt to read its stage and `correction_allowed`. Paper without a photo
  may have status `none`.
  `dispute` and `resolve` return grades. Resolution is `upheld`, `voided`, or `overturned`
  with `criteria_met`. A correction posts `{markdown,choice?}` for `{success,feedback_markdown}`.
  A wrong choice requires both the right option and an explanation.
- `GET /courses/{cid}/lessons/{concept_id}` returns `{status:"generating"}` or
  `{concept_id,markdown,generated_at,sources}`. POST `regenerate` replaces the lesson.
  On 502 `lesson_failed` during the initial read or polling, show `error`. **Try again**
  posts to `regenerate` before polling the lesson again.
  Version 1 component fences use stable block IDs. Checks (`mcq_check`, `numeric_answer`,
  `formula_answer`, `ordering`, `faded_worked_example`) issue `{item_id,mode:"lesson"}`.
  They count as supported practice. The route retains block and attempt IDs. While a check
  is open, render only that block with its own scaffolding and the attempt. Omit the
  surrounding lesson, its sources and its tutor. Offer an explicit return to the lesson.
  `predict_reveal` uses `reveal`, `step_trace` uses `steps`, and `function_plot` uses
  `function,a,b,c` for linear, quadratic, sine or exponential plots.
- `tutor/stream` takes `message`, exactly one of `attempt_id` or `concept_id`, and optional
  `history_id` and `assisted`. A concept consent conflict (409 with `detail,attempt_id`)
  asks for permission. Show the server's 409 detail and retain the draft on rejection. The
  mounted tutor retains its conversation during mutations and stays hidden between
  commit and reveal. Stream events include `activity`, `delta.text`, `error.message`
  and final `result.{message,citations,history_id}`. In-app citations use
  `material_digest,page,page_end?,path?,excerpt?`.

## Exams and worksheets

- POST `mocks/preview` with the creation options before enabling Start. Show `question_count`,
  `estimated_minutes` and timed `minutes`. Respect `needs_confirmation` and resume
  `open_mock_id`. Never request question data to preview a paper.
- POST `mocks` with `{kind,delivery,timed,minutes?,timezone}`. Timed durations accept
  5–600 whole minutes. Mock and worksheet creation and worked example reads use the
  same browser timezone as Today. Ordinary mocks accept `concept_ids`
  and `include_generated`. Starting a reserved paper outside its planned window requires
  explicit confirmation and `outside_window_ok: true`.
- GET `mocks` returns `{mocks:[...],reserved_paper}`. Offer the reserved paper only for `available`. The client reads `mock_id,kind,delivery,timed,
started_at,ends_at,submitted_at,finished_at,now,gating,exam_conditions_until`.
  Recheck on window focus and when the server's exam conditions expire.
- GET `mocks/{mid}` includes `state,items,answers,attempts,results,summary`. Each new
  server `now` resets the clock offset. At expiry the client checks the server clock
  again before submitting. If the response is lost, it polls for `submitted_at`.
- The browser shows one question at a time. Drafts, uploads and saves belong to the exam.
  Browser answers serialize PUTs to `answers/{item_id}` with a fresh key, JSON `keep_images`
  and only new `images[]`. The answer lists retained API-relative URLs first, then new URLs
  in upload order. Local ink uses the answer path until attached. Submission waits for all
  saves to settle, lists unsaved questions and uses the last saved drafts.
- Review & finish collects optional confidence. Back restores editing. Confirm only at Submit exam. Browser
  `submit` and paper `finish` send `{confidence:{item_id:1..4}}`, including ratings already
  selected at automatic submission. Totals wait for self-mark decisions.
- **Print today's set** posts `{course_id,timezone}` to `/study/today/worksheet` for
  `{worksheet_id}`. GET `/study/worksheets?status=open` lists `worksheets` by `worksheet_id`,
  `course_id` and `plan_date`. Today combines this list with the plan's set resumes.
  GET `/study/worksheets?status=awaiting_review` supplies **Finish reviewing** links for
  finished sheets with outstanding marks or corrections, even on an empty plan.
  GET `/study/worksheets/{wid}` supplies the paper view. Return to the course's Today tab.
- The paper view links to `pdf`, `pdf?format=html` and `solutions/pdf`. Solutions appear only after server-confirmed completion. Both formats reject early access. Timed paper mocks start with POST `mocks/{mid}/start` after
  printing. Optional confidence comes before **I finished**, which posts `finish` once and
  opens the first unchecked answer. The checklist shows points from checked criteria.
- POST `items/{id}/self-grade` with `{criteria_met}` and optionally `items/{id}/photo`
  with repeated multipart `images[]`. Both mocks and worksheets use item IDs here.
  Enable photos only after `self_mark: "saved"` with `criteria_met` (possibly empty).
  On 409 `self_grade_required`, refresh the checklist and keep the selected photos.
  Refetch after each write and poll pending grades. Match
  `summary.agreement[{item_id,agree}]` by item. Corrections and disputes open the attempt.

## Reports and checks

- `progress` supplies `coverage.{touched_weight,demonstrated_weight}` as fractions,
  `self_graded.{passes,verified_passes,unverified_passes}`, `calibration[{confidence,rated,
verified,unverified,full_credit}]` and `offloading.{attempts_committed,assisted_attempts,
solution_or_worked_step_before_attempt}`. Error rows use `attempt_id,item_id,concept_ids,
ts,named_error,error_severity,verified,corrected` and link to attempts.
  Show all three self-graded counts. Verified and unverified passes sum to total passes.
  Withheld error rows and diagnostic predictions hide the error or outcome.
- `diagnostics` supplies `log_loss.{fsrs,elo}` and `predictions[{model,attempt_id,key,ts,p,outcome}]`.
- Run `npm test -w apps/web -- src/study` for the HTTP fixtures and `npm run verify:web`
  for repository checks and the production build. The home-page smoke test
  (`npm run test:e2e`) does not exercise integrated study endpoints, PDF rendering, model
  grading or physical camera and pen input.
- With the API environment active, run `python apps/web/scripts/study_schema.py` to check the
  generated field inventory against the Pydantic schemas. Regenerate with `--write` after
  contract changes. The Node-only web build checks projection keys against that inventory.
