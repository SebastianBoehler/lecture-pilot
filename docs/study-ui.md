# Study UI integration

The standalone client lives in `apps/web/src/study/`. All HTTP paths below use the shared
`/api` prefix. Course study paths start at `/courses/{cid}/study`. See `types.ts` for plans,
knowledge and reports, and `attemptTypes.ts` for attempts, grades and exams. These are client
projections. The server owns scheduling, permissions, time limits and evidence.

## Navigation and personal data

- The header shares the same theme and language settings across courses, study sessions
  and exams. Theme tokens cover light and dark palettes, typography, focus and reduced
  motion. The primary course tabs are Today, Topics, Progress and Exams.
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
next_due_at, item_count, has_lesson, owner_flags.not_examined, delayed_passes, facets`. Weights are fractions.
  Progress groups each practised topic by skill. Each facet has `facet, state, delayed_passes, observations`.
  Topics whose state or any facet is `needs_work` or `relearning` come first and link to their lesson.
  Show **Mastered** only at `demonstrated_after_delay` with two delayed passes on different
  later days. Apply this separately to the whole topic and each skill. Never infer mastery
  from an immediate pass, assisted work, a self-mark or a total score.
  Counts include `attempts, unaided_passes, failures, self_graded_passes`. Rename and
  exclusion use PATCH. Merge posts `{into,from[]}`. Both return the surviving concept.
- `items?concept_id=` returns `items[{item,status,reserved,origin,form,est_minutes,evidence_state}]`.
  Reserved items hide their stem until practice. Flagging posts `{reason}` to the item's
  `flag` route. Graph layout loads ELK in a worker only when the graph opens. Arrows mark
  prerequisites and dashed lines mark confusable concepts. The graph follows the selected
  topic and its direct neighbours. Search covers all groups, even beyond the displayed ten.
  Lessons put ready lessons first. Only the explicit lesson action opens the generation route.

- Topics polls `GET /courses/{cid}/knowledge/areas` with `useJob` on 202. On a nonempty
  result, refresh concepts to read their new `area_id`. Search and mastery filtering still
  work during generation, on empty data and on failure. The map splits space by positive
  exam weight. A tile filters the list, as does the area selector, which includes zero
  weights. Area colours follow `order`. Evidence uses a separate monochrome scale and text.
  Edit topic can PATCH `areas/{id}` with `{title}` or `concepts/{id}` with `{area_id}`.

## Today

- `GET /study/today?timezone=` uses the browser's IANA zone; the server plans in the saved
  settings zone. When the plan's `timezone` differs, the app PUTs the browser zone to
  `/study/settings` once (keeping `daily_minutes`). See [the plan contract](study-today.md)
  and [the bilingual text codes](study-plan-codes.md). Render `PlanNote.code` and `params` in the
  active UI language. Never render audit reasons, private method names or storage ids.
- Display one `next_action` per course. Open `set` by mock or worksheet ID, `attempt`
  by attempt ID, `setup` in Materials, and `entry` by matching `entry_id` in entries
  or pending. A null action carries `waiting`. Distinguish the next check date, the
  overnight limit, missing problems, exam day, a past exam date, completion and a paused
  course (0 minutes a day, with a link to its settings). Review entries append "ready early"
  or "first planned n days ago" from `pulled_forward` and `overdue_days`.
- **Next step** on a finished result goes straight into the next planned question, lesson or
  worked example, keeping the confidence and self-mark steps of the result before it. Today
  shows a re-entry after a break, an exam or set, an error review and the end of today's work.
- Course Today reserves a row for the start action and minutes studied against
  `time_available`. The queue excludes the current step. The exam aside shows a single
  risk sentence and a link to `/courses/{cid}/proposal`. That page names affected topics,
  explains any remaining shortfall and checks that all affected IDs resolve before applying.
- Today warms the lessons of the next three planned teaching entries (`warmLessons.ts`: one
  `GET` per lesson per tab, errors ignored), so a lesson is usually ready when opened.
- After the reveal, when no checklist or per-criterion verdicts show the criteria (e.g. after
  "I don't know"), the reference lists what a complete answer contains.
- Only a visible teaching entry (`learn` or `lesson`) requests
  `GET /courses/{cid}/posters/{concept_id}`. Poll on 202. Use type alone while waiting,
  on failure or for a typographic poster. Draw steps, bars, flows, timelines, formulas
  and function plots locally. The latter use the lesson evaluator. Checks and resumes
  never request or display posters. `hide_method_title` also suppresses the title and
  area colour. Home keeps a compact text summary across courses.
- When `beyond_today` is true, **Keep going** reads `POST /study/today/more` with
  `{course_id,timezone,minutes:30}`. Show the first returned entry. Reading this list
  never issues an attempt. A re-entry warm-up does not name its topic.
- `deadline_risk.proposal.accept` sends the provided POST body to this course's override
  path only. Refresh the plan on success. `unavoidable` adds that the gap remains after it. The only pacing controls are this proposal
  and Keep going. Each course has its own time allowance, including learned pace.
- Pass `{entry_id,item_id?,mode,timezone}` to `attempts` for practice; without `item_id` the
  server picks the entry's next untried item. A lesson opens its
  concept, exams open the launcher and an error review without an issue mode opens a
  previous attempt. On `attempt_open_elsewhere` offer the linked attempt. Open any
  assigned `worked-examples/{id}?timezone=` first. A 404 `no_worked_example` allows
  practice, other failures have retry. Never issue set items as individual practice.
- Keep worksheet printing and unfinished review available. Deduplicate open sets against
  the action the server chose.

## Study session

- `SessionProvider` lives above the routes. The dock uses the active course and exactly
  one server-issued lesson or attempt scope. Replies retain the server's `history_id`
  in memory per scope. The service has no cross-scope conversation identifier.
- Below 1100 px the dock and reading pane occupy separate rows. Canvas commands
  scroll the pane and restore its position on return. A visible lock covers both tutor and
  voice during exam restrictions and from commitment until self-marking and grading
  finish. A self-marked paper can have grade status `none`. Before commitment
  assistance requires explicit consent. Show citations only for a normal lesson or
  after reveal. All tutor requests remain subject to server gating.
- After the reveal, an empty attempt conversation offers one starter question in the tutor
  row: "Walk me through the first step" after "I don't know", "Where did my answer go
  wrong?" after a named error. The server picks the teaching move from the evidence.
- `canvasTargets.ts` registers only mounted lesson, block, item and source elements.
  Focusing a missing target fails without opening or generating material.
- One dock serves text and voice with one transcript (`Transcript.tsx`): text turns, voice
  captions and view chips in arrival order. Voice is push-to-talk only (hold the button,
  or Enter to latch; Space only on the talk button or plain text of the lesson reading
  surface, `[data-reading]`); a press during a reply barges in. The hold owner and Space
  live in `useVoiceCall`, so collapsing keeps a Space hold; a pointer hold whose button
  unmounts is cancelled and muted. Every local teardown sends DELETE, and results from an
  older connection are ignored. Collapsed during a call, the dock keeps status, meter, the
  last two captions, talk and End. Tutor captions join the thread only once `played`, else
  as "Interrupted". The composer draft lives in the session
  thread, so a call never loses it; Use text ends the call and keeps its captions. `voice/`
  holds the call state machine, the WebRTC transport (audio only, no data channel) and the
  controls; [voice tutor](voice.md) has the wire contract. While any problem in the course is
  unanswered and unaided, voice starts only after one assisted consent that names how many
  problems it covers.
- Canvas commands (`focus`, `highlight`, `open_page`, `show_plot`, `open_lesson`) from
  either stream go through `view/useCanvasCommands.ts`: serial, once per id, at most one
  annotation and one viewer, never taking focus; a reset drops queued and in-flight ones
  without painting or acknowledging them. A lesson without a heading is unavailable. Wheel, touch,
  scroll keys or a selection in the lesson pause following, also while a target loads; the
  tutor panel and arrow keys in a text field do not. A scroll pause ends when a new command
  comes after 15 s without scrolling; "Pause following" holds until resume. A chip click
  shows its view even while paused. A voice command
  gets exactly one ack: `deferred` while paused (resume shows it without another ack),
  `shown` only once its own target (the lesson heading, the exact quote, the viewer) is
  painted and visible above the dock, else `failed`. A quote that cannot be marked exactly
  is not shown at all. Text-chat commands are never acknowledged.

## Attempts, lessons and tutor

- An item carries `id, revision, family_id, concept_ids, form, origin, points, est_minutes,
stem, subparts[{label,stem,points?}], choices[{id,text}], anchors, variant, ordering_steps, final_answer?, asks_working`.
  Final answers (`number` or `expression`) use the numeric field. Numeric and choice
  questions accept working as Markdown and photos. Prompt for the reasoning explicitly
  when `asks_working` is true because those steps count toward the grade.
  Only after reveal show attempt anchors and tutor citations.
  Ordering uses shuffled `ordering_steps[{id,text}]` with opaque IDs. A move or **Keep this
  order** records a response. An MCQ with `without_choices` uses free response.
- `GET attempts/{aid}` restores `attempt_id, course_id, stage, mode, variant, item, assisted,
paper, mock_id, worksheet_id, help_used, help, answer, confidence, reveal, self_mark,
criteria_met, grade, correction_allowed, correction`. Nullable values can be absent.
  Browser drafts use `study:` plus the attempt API path. Text and ink strokes use local
  storage. IndexedDB stores photos. A committed attempt clears the local draft even when
  another tab committed it. Attach or clear ink first. A commit refused with 409
  `answer_committed_elsewhere` (another tab won) offers **Load saved answer**.
- Under the attempt, `help` takes `{level}`. The server persists
  `{level,content_markdown,source_item_id?,before_commit,at?}`. Pre-commit help requires
  consent and counts as assisted. A failed correction offers post-commit worked help only
  when `worked_help_available`; otherwise it offers the topic's lesson and the tutor.
- `answer` takes multipart `idempotency_key` (attempt ID), `markdown`, `could_not_start`,
  optional `choice`, `numeric`, JSON `ordering` and repeated `images[]` (JPEG or PNG).
  Saved answers use API-relative `images` URLs. The ordinary flow goes from `issued` to
  `committed`, then `confidence` takes `{confidence: 1..4}` before `rated`. A confirmed
  inability to start goes directly to `rated`. A 409 `confidence_required` on reveal or
  help restores the confidence step and hides feedback. The UI chains `reveal` right after
  the rating. Keyboard: the answer box takes focus on pointer devices, Ctrl/⌘+Enter commits,
  keys 1–4 rate confidence.
- `reveal` returns the attempt with `reference_markdown, worked_solution_markdown,
criteria[{id,text,points,facet?,required}], criteria_source, option_explanations, correct_choice, correct_choice_text,
numeric_answer, ordering_solution` in its reveal object. The UI uses `self_mark` for
  gating across `revealed, graded, correcting, done`. Only `saved`, `skipped` or
  `not_needed` (a certain answer-key grade: MCQ, ordering, exact numeric) exposes feedback. POST `self-mark` with `{criteria_met}`. Only non-paper items allow `{skip:true}`.
- `grade` carries `status, grader, withheld, verdicts[{criterion_id,met,outcome,basis?,quote?,region?}], score,
max_score, named_error, error_severity, correction_hint, uncertain, disputed, verified,
outcome, error, dispute_allowed`. Only `dispute_allowed: true` offers **Dispute grade**.
  Match verdicts to criterion text by ID. Display `met`, `unmet`, `unclear` (couldn’t
  verify) and `not_elicited` (not asked by the task, no effect on the pass) separately. An
  unclear required criterion withholds evidence. Show supporting quotes and number the photos from one.
  Severity is `minor|major|conceptual`. Poll `pending`, retry `failed` via
  `regrade`. With `withheld: true`, say that the grade appears after the learner's mark, without any grade, error,
  correction or verdict. Set totals and concept scores wait for all marks. After grading,
  refetch the attempt to read its stage and `correction_allowed`. Paper without a photo
  may have status `none`.
  `dispute` and `resolve` return grades. Resolution is `upheld`, `voided`, or `overturned`
  with `criteria_met`. A correction posts `{markdown,choice?}` for `{success,feedback_markdown}`.
  A wrong choice requires both the right option and an explanation.
- `GET /courses/{cid}/lessons/{concept_id}` returns `{status:"generating"}` or
  `{concept_id,markdown,generated_at,sources}`. POST `regenerate` replaces the lesson;
  **Explain differently** sends `{request, remember}` (remember is on by default).
  On 502 `lesson_failed` during the initial read or polling, show `error`. **Try again**
  posts to `regenerate` before polling the lesson again.
  Version 1 component fences use stable block IDs. Checks (`mcq_check`, `numeric_answer`,
  `formula_answer`, `ordering`, `faded_worked_example`) issue `{item_id,mode:"lesson"}`.
  They count as supported practice. The route retains block and attempt IDs. While a check
  is open, render only that block with its own scaffolding and the attempt. Omit the
  surrounding lesson, its sources and its tutor. Offer an explicit return to the lesson.
  `predict_reveal` uses `reveal`, `step_trace` uses `steps`, and `explainer` uses
  `explainer,insight`: `explainer/` draws its layers as SVG with sliders and live readouts,
  `plotTree.ts` evaluates the server-parsed trees (never text), random layers use a seeded
  generator, and the insight stays hidden until the learner asks for it.
- `tutor/stream` takes `message`, exactly one of `attempt_id` or `concept_id`, and optional
  `history_id` and `assisted`. A concept consent conflict (409 with `detail,attempt_id`)
  asks for permission. Show the server's 409 detail and retain the draft on rejection. The
  mounted tutor retains its conversation during mutations and stays hidden between
  commit and completed grading. Stream events include `activity`, `delta.text`, `canvas.command`, `error.message`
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
  explicit confirmation and `outside_window_ok: true`. A planned `mock` entry on Today
  starts in one step: POST `mocks` with `{entry_id, timezone}` and open the returned mock
  (no setup screen); a `sealed_mock` entry opens the exam tab for its confirmation.
- GET `mocks` returns `{mocks:[...],reserved_paper}`. Offer the reserved paper only for `available`. The client reads `mock_id,kind,delivery,timed,
started_at,ends_at,submitted_at,finished_at,now,gating,exam_conditions_until`.
  Recheck on window focus and when the server's exam conditions expire.
- GET `mocks/{mid}` includes `state,items,answers,attempts,results,summary`. Each new
  server `now` resets the clock offset. At expiry the client checks the server clock
  again before submitting. If the response is lost, it polls for `submitted_at`.
- The browser shows one question at a time. On phones, sets with more than five questions
  use a question picker with answer status. Switching questions moves focus to the selected heading. Drafts, uploads and saves belong to the exam.
  Text and numeric edits wait 250 ms for more input. Submission flushes pending edits.
  Browser answers serialize PUTs to `answers/{item_id}` with a fresh key, JSON `keep_images`
  and only new `images[]`. The answer lists retained API-relative URLs first, then new URLs
  in upload order. Local ink uses the answer path until attached. Submission waits for all
  saves to settle, lists unsaved questions and uses the last saved drafts.
- Review & finish collects optional confidence. Back restores editing. Confirm only at Submit exam. Browser
  `submit` and paper `finish` send `{confidence:{item_id:1..4}}`, including ratings already
  selected at automatic submission. Totals wait for self-mark decisions.
- **Print today's set** posts `{course_id,delivery:"paper",timezone}` to
  `/study/today/worksheet` for `{worksheet_id}`; **Answer today's set on screen** posts
  `delivery:"browser"` and opens the untimed on-screen set (`BrowserExam` with worksheet
  copy, worked examples to study first, then **Worksheet results**). GET `/study/worksheets?status=open` lists `worksheets` by `worksheet_id`,
  `course_id` and `plan_date`. Today combines this list with the plan's set resumes.
  `review_mock_ids` links to unfinished exam reviews, independently of the next practice.
  GET `/study/worksheets?status=awaiting_review` supplies **Finish reviewing** links for
  finished sheets with outstanding marks or corrections, even on an empty plan.
  GET `/study/worksheets/{wid}` supplies the paper or on-screen view by `delivery`. Return to the course's Today tab.
- The paper view links to `pdf`, `pdf?format=html` and `solutions/pdf`. Solutions appear only after server-confirmed completion. Both formats reject early access. Timed paper mocks start with POST `mocks/{mid}/start` after
  printing. Optional confidence comes before **I finished**, which posts `finish` once and
  opens the first unchecked answer. The checklist shows points from checked criteria.
- POST `items/{id}/self-grade` with `{criteria_met}` and optionally `items/{id}/photo`
  with repeated multipart `images[]`. Both mocks and worksheets use item IDs here.
  Enable photos only after `self_mark: "saved"` with `criteria_met` (possibly empty).
  On 409 `self_grade_required`, refresh the checklist and keep the selected photos.
  Refetch after each write and poll pending grades.
  `summary.unresolved_items` gates the totals for both formats. After every mark, distinguish
  `verified_score` from `self_graded_score` when reporting the final score. Use
  `summary.unresolved_item_ids` to flag outstanding questions. Match
  `summary.agreement[{item_id,agree}]` by item. Corrections and disputes open the attempt.

## Reports and checks

- Progress uses the plan date and exam date, both inclusive. With over 14 days left,
  group whole weeks first and keep at least seven individual days before the exam.
  Count topics in `demonstrated_after_delay`, distinct concepts in today's teaching
  entries, and reviews due by today, excluding early reviews. The mock action opens Exams.
- `progress` supplies `coverage.{touched_weight,independent_weight,demonstrated_weight}`
  as fractions, `delayed.{checked,passed,answer_seconds}` for timed individual checks,
  `self_graded.{passes,verified_passes,unverified_passes}`, `calibration[{confidence,rated,
verified,unverified,full_credit}]` and `offloading.{attempts_committed,assisted_attempts,
solution_or_worked_step_before_attempt}`. Error rows use `attempt_id,item_id,concept_ids,
ts,named_error,error_severity,verified,corrected` and link to attempts. Show each row's day in
  the plan's time zone and whether its correction is done, not yet right (`false`) or open.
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
