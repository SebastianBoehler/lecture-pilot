# Study sets: mocks, worksheets and PDFs

Part of the [study HTTP API](study-api.md). Same conventions: paths are relative to the API
root, writes need the exact local origin, and private item data never appears before reveal.

## Mocks (`/courses/{cid}/study/mocks`) and worksheets

- `POST /mocks` `{kind: mock|sealed, delivery: browser|paper, timed: bool, minutes?: 5..600,
concept_ids?, include_generated?, outside_window_ok?, timezone?, entry_id?}` → 201 `SetView` (200 with
  the open mock). Selection: weight-proportional minutes per concept, past exams then
  exercise sheets (generated on request), avoiding items seen in 7 days, repeated families
  and a family's last unseen item (`selection_note` counts those still used), interleaved.
  `sealed` = the sealed paper in page order; outside its planned window (computed like
  Today, with `timezone`) it needs `outside_window_ok: true` (else 409 `{reason:
"outside_window"}`); a written sealed paper → 409. With `entry_id` (a `mock` entry of
  today's plan, computed with `timezone`) the mock holds exactly that entry's items, timed to
  their working-time sum; an id no longer in the plan → 409 `{reason: "entry_gone"}`.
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
  self-grade, not "could not start") or disputed answers. Disputes contribute no points
  until resolved. Topic scores count only relevant criteria. Joint criteria contribute to
  each affected topic and count once in the overall score. Photo uploads require paper delivery.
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
