# Study UI integration

The standalone client lives in `apps/web/src/study/`. All HTTP paths below use the shared
`/api` prefix. Course study paths start at `/courses/{cid}/study`. See `types.ts` for plans,
knowledge and reports, and `attemptTypes.ts` for attempts, grades and exams. These are client
projections. The server owns scheduling, permissions, time limits and evidence.

## Courses and materials

- `shared/courseApi.ts` reads `GET /courses` as an array of course records or
  `{id, error}`. A damaged record shows an error alongside the usable courses.
- `POST /courses/{cid}/materials` repeats multipart `files` with relative paths. The response
  has `files`, `supported_uploads` and `results[{path, status, unchanged, error?}]`. Match each
  file by path. Status is `uploaded`, `ignored` or `rejected`. An uploaded file with
  `unchanged: true` has its own label. A missing result is an error.
- Under `/courses/{cid}/knowledge`, `status` and `ingest` supply
  `state, steps[{name,state,done,total,error?}], files, counts, cost_usd_estimate, warnings`.
  Counts include `concepts, items_authentic, items_generated, items_hidden`. Material rows
  carry `path, kind, role, role_source, pairs_with, sealed, seal_decision_pending, page_count,
pages_extracted, status, error`. PATCH one of `role`, `pairs_with` or `sealed` at a time.
  Unsealing requires confirmation.
- `concepts` supplies `concepts[]` and `edges[{from,to,kind}]`. Concepts carry
  `id, title, summary, kind, exam_weight, weight_basis, evidence_state, counts, last_attempt_at,
next_due_at, item_count, has_lesson, owner_flags.not_examined`. Weights are fractions.
  Counts include `attempts, unaided_passes, failures, self_graded_passes`. Rename and
  exclusion use PATCH. Merge posts `{into,from[]}`. Both return the surviving concept.
- `items?concept_id=` returns `items[{item,status,reserved,origin,form,est_minutes,evidence_state}]`.
  Reserved items hide their stem until practice. Flagging posts `{reason}` to the item's
  `flag` route. Graph layout loads ELK in a worker only when the graph opens. Arrows mark
  prerequisites and dashed lines mark confusable concepts.

## Today

- `GET /study/today?timezone=&locale=` uses the browser's IANA zone and the UI language.
  The plan supplies `date, generated_at, timezone, daily_minutes, total_minutes, allocations,
courses`. Each course supplies `course_id, title, ready, exam_date, days_remaining, phase,
minutes, planned_minutes, spent_today_minutes, entries, pending, messages, displaced,
uncovered`. The HTTP projection uses `uncovered[{concept_id,title,exam_weight}]` and
  `displaced[{entry,reason}]`.
- Entries carry `entry_id, kind, mode, label, public_reason, hide_method_title, variant,
item_ids, item_id, attempt_ids, concept_ids, worked_example_item_id, est_minutes, due_on,
overdue_days`. Show the public label and reason. Hidden entries also suppress the raw
  displacement reason. The server must make both public strings neutral.
- `resume` opens an existing attempt. `lesson` opens its concept. `mock` and `sealed_mock`
  open exam setup. For `learn, review, probe, placement, mixed, error_review`, the server
  projects the first unattempted member of `item_ids` as `item_id`. Send
  `{entry_id,item_id,mode}` to `attempts`. The server binds the variant. An error review with
  no issue mode opens its original attempts. If assigned, first fetch
  `worked-examples/{id}` for `{item,worked_solution_markdown}`. That read counts as study.
- Global edits PUT `{daily_minutes,timezone}` to `/study/settings`. A new course can set an
  initial `daily_minutes` pin. Subsequent changes post `{kind:"set_course_minutes",value}`
  to the course's `overrides`. Skipping placement posts `{kind:"skip_placement"}`.

## Attempts, lessons and tutor

- An item carries `id, revision, family_id, concept_ids, form, origin, points, est_minutes,
stem, subparts[{label,stem,points?}], choices[{id,text}], anchors, variant, ordering_steps`.
  Ordering uses shuffled `ordering_steps[{id,text}]` with opaque IDs. A move or **Keep this
  order** records a response. An MCQ with `without_choices` uses free response.
- `GET attempts/{aid}` restores `attempt_id, course_id, stage, mode, variant, item, assisted,
paper, mock_id, worksheet_id, help_used, help, answer, confidence, reveal, self_mark,
criteria_met, grade, correction_allowed, correction`. Nullable values can be absent.
  Browser drafts use `study:` plus the attempt API path. Text and ink strokes use local
  storage. IndexedDB stores photos. Commit clears the draft. Attach or clear ink first.
- Under the attempt, `help` takes `{level}`. The server persists
  `{level,content_markdown,source_item_id?,before_commit,at?}`. Pre-commit help requires
  consent and counts as assisted. A failed correction offers post-commit worked help.
- `answer` takes multipart `idempotency_key` (attempt ID), `markdown`, `could_not_start`,
  optional `choice`, `numeric`, JSON `ordering` and repeated `images[]` (JPEG or PNG).
  Saved answers use API-relative `images` URLs. The ordinary flow goes from `issued` to
  `committed`, then `confidence` takes `{confidence: 1..4}` before `rated`. A confirmed
  inability to start goes directly to `rated`.
- `reveal` returns the attempt with `reference_markdown, worked_solution_markdown,
criteria[{id,text,points}], criteria_source, option_explanations, correct_choice,
numeric_answer, ordering_solution` in its reveal object. The UI uses `self_mark` for
  gating across `revealed, graded, correcting, done`. Only `saved` or `skipped` exposes
  feedback. POST `self-mark` with `{criteria_met}` or `{skip:true}`.
- `grade` carries `status, grader, withheld, verdicts[{criterion_id,met,quote?}], score,
max_score, named_error, error_severity, correction_hint, uncertain, disputed, verified,
outcome, error`. Severity is `minor|major|conceptual`. Poll `pending`, retry `failed` via
  `regrade`, and respect withheld scores. Paper without a photo may have status `none`.
  `dispute` and `resolve` return grades. Resolution is `upheld`, `voided`, or `overturned`
  with `criteria_met`. A correction posts `{markdown,choice?}` for `{success,feedback_markdown}`.
  A wrong choice requires both the right option and an explanation.
- `GET /courses/{cid}/lessons/{concept_id}` returns `{status:"generating"}` or
  `{concept_id,markdown,generated_at,sources}`. POST `regenerate` replaces the lesson.
  Version 1 component fences use stable block IDs. Checks (`mcq_check`, `numeric_answer`,
  `formula_answer`, `ordering`, `faded_worked_example`) issue `{item_id,mode:"lesson"}`.
  They count as supported practice. The route retains block and attempt IDs.
  `predict_reveal` uses `reveal`, `step_trace` uses `steps`, and `function_plot` uses
  `function,a,b,c` for linear, quadratic, sine or exponential plots.
- `tutor/stream` takes `{message,attempt_id?,concept_id?,history_id?,assisted?}`.
  A concept conflict (409 with `detail,attempt_id`) requires assistance consent. The
  mounted tutor retains its conversation during mutations and stays hidden between
  commit and reveal. Stream events include `activity`, `delta.text`, `error.message`
  and final `result.{message,citations,history_id}`. In-app citations use
  `material_digest,page,page_end?,path?,excerpt?`.

## Exams and worksheets

- The course exam tab always allows an ordinary mock or re-entry into an open exam.
  POST `mocks` with `{kind,delivery,timed,minutes?}`. The server selects items.
  Offer `sealed` only when the plan includes a sealed mock. GET returns `{mocks:[...]}`.
  Each summary needs `mock_id,kind,delivery,timed,started_at,ends_at,submitted_at,finished_at`.
  An open timed or sealed mock pauses tutor, hints and lessons for that course. Recheck
  on window focus and at expiry when the list includes server `now`.
- `GET mocks/{mid}` includes those fields plus `now,state,items,answers,attempts,results,
summary`. Use server `now` and elapsed monotonic time. For browser answers, serialize
  PUTs to `answers/{item_id}` with a fresh key, JSON `keep_images` and only new `images[]`.
  The returned answer must list retained image URLs first, then new URLs in upload order.
- After confirmation the UI locks answers and collects optional confidence before feedback.
  Browser `submit` and paper `finish` send `{confidence:{item_id:1..4}}`. An expired browser
  exam submits once with empty ratings. GET supplies `results` as attempts and
  `summary.{score,max_score,verified_score,by_concept,agreement}`. Concept rows carry
  `concept_id,title,score,max_score,items,named_errors`. Totals wait for self-mark decisions.
- **Print today's set** posts `{course_id?}` to `/study/today/worksheet` for `{worksheet_id}`.
  Resume at `/worksheets/{wid}`. The client expects `GET /study/worksheets/{wid}` to share
  the paper fields `items,attempts,finished_at,results,summary`. It uses
  `attempts[item_id]` for the worksheet's confidence keys. Worksheet item routes use
  attempt IDs. Mock item routes use item IDs.
- The paper view opens `pdf` and `solutions/pdf` separately. The server chooses PDF or
  print HTML and logs early solution access as assisted. **I finished** locks the paper
  before confidence. After `finish`, each result needs its reveal and checklist.
  POST `items/{id}/self-grade` with `{criteria_met}`. Display points from checked criteria.
  Optional `items/{id}/photo` takes multipart `images[]`. Refetch after each write.
  Match `summary.agreement[{item_id,agree}]` to the question. A disputed grade opens the
  attempt for adjudication. The server decides verification and scheduling.

## Reports and checks

- `progress` supplies `coverage.{touched_weight,demonstrated_weight}` as fractions,
  `self_graded.{passes,verified_passes,unverified_passes}`, `calibration[{confidence,rated,
verified,unverified,full_credit}]` and `offloading.{attempts_committed,assisted_attempts,
solution_or_worked_step_before_attempt}`. Error rows use `attempt_id,item_id,concept_ids,
ts,named_error,error_severity,verified,corrected` and link to attempts.
- `diagnostics` supplies `log_loss.{fsrs,elo}` and `predictions[{model,attempt_id,key,ts,p,outcome}]`.
- Run `npm test -w apps/web -- src/study` for the HTTP fixtures and `npm run verify:web`
  for repository checks and the production build. The home-page smoke test
  (`npm run test:e2e`) does not exercise integrated study endpoints, PDF rendering, model
  grading or physical camera and pen input.
