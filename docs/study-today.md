# Study plan API (`/study/today`)

The plan surface of the study HTTP API (see `study-api.md` for the general rules).
The server owns the schedule. It picks the next action, holds a check until it
can count, and replans after missed days. The learner never decides when to
review. Learner-facing text is a `PlanNote {code, params}` that the client
renders. The codes are listed in `study-plan-codes.md`. Scheduling rules are in
`study-core.md` ("Pace").

## Settings and overrides

- `GET /study/settings` / `PUT /study/settings` `{daily_minutes: 0..1440, timezone}`.
  `daily_minutes` is the **default time per course** for a course without a pin
  or a learned pace. It is not a global budget shared across courses. The timezone
  defaults to the host zone; unknown IANA names → 422.
- `POST /courses/{cid}/study/overrides` → 204, one of:
  - `{kind: "set_course_minutes", value: 0..1440}` pins this course's time per day
    (0 closes the course for now).
  - `{kind: "deprioritise", concept_ids: [...]}` sets topics aside: no new work on
    them, and their uncovered weight stops counting toward deadline risk.
  - `{kind: "reprioritise", concept_ids: [...]}` brings them back.
  - `{kind: "set_relevance", concept_ids: [...], relevance: core|normal|unlikely|skip}` is
    the learner's call on how likely topics are examined (the Topics page sends a whole area
    or one topic). It scales the planner's weight (core ×3, unlikely ×0.25, skip ×0: no new
    work, and a skipped prerequisite no longer blocks what builds on it) and shows as
    `ConceptView.owner_flags.relevance`. `relevance` without `set_relevance` → 422.

  **Pass first** (`study/plan_core.py`, heuristic): the core is the heaviest active topics,
  by weight after the relevance call, up to 60 % of the total, plus their prerequisites. New
  core topics always come first, in the course's teaching order (`study/course_order.py`:
  prerequisites first, then where the script, slides or notes first teach the topic, files in
  natural order), and each starts with its easiest authentic problem that stands on its own
  and needs no topic the learner has not met yet (a preference: later problems may stretch;
  `study/plan_new_work.py:within_reach`). When the days left cannot cover every open topic (the
  deadline-risk estimate) and under 90 % of the core's weight is secured (solved alone once),
  new topics outside the core leave the new-work queue: they fill only minutes left over (not
  on the last study day, and not while a core topic still waits on a placement check or a
  prerequisite learned today), the rest wait under Keep going, and the plan says so with
  `pass_first`. Reviews and mastery checks are never held back.

  **Building on prerequisites** (`CourseContext.prerequisites_ready`, heuristic): a new
  topic waits for a prerequisite pass, an explicit skip or a successful correction on
  verified taught work. Revealing a solution or selecting “I don’t know” does not unlock
  dependent work. A missed placement, mock or probe on an untaught topic leads to teaching
  before a review. Placement avoids topics that depend on a missed
  one until it is known (`plan_placement.placement_misses`). A probe never reuses an item
  answered earlier the same day.

  **Exams** (`study/plan_endgame.py`, heuristic). Before the endgame (the last ~20 % of the
  runway) a short timed progress exam (10–25 min of timed work, at most a quarter of the time
  left after due checks, plus review time, at most every
  second day) tests topics worked on before today whose check is not owed today, once there
  are three; the endgame mock (20–90 min, every third day) covers the syllabus. Either is
  planned after the day's due checks, never with a re-entry warm-up, and spends a fresh item
  only when each of its topics keeps fresh ones for its own checks
  (`plan_reserve.spare_for_practice`). Start it with `POST /mocks {entry_id}`. The learner
  can also start a practice exam at any time from the exam tab.

  Unknown concept ids → 422. There is no skip-placement decision. Placement is
  bounded by the system (old `skip_placement` events still replay).

## `GET /study/today?timezone=`

→ `TodayView {date, generated_at, timezone, total_minutes, courses:[CourseToday]}`.
`total_minutes` = planned minutes over all courses. The global `daily_minutes`
and `allocations` fields are gone.

`CourseToday {course_id, title, exam_date?, ready, days_remaining|null, status?,
phase|null, time_available, time_basis?, minutes, planned_minutes,
spent_today_minutes, mixed_share, next_action|null, waiting?, entries:[EntryView],
more_available, pending:[EntryView], displaced:[{entry, reason: PlanNote}],
uncovered:[{concept_id, title, exam_weight, state, at_risk, reason: PlanNote}],
needs_another_problem:[{concept_id, family_id, reason: PlanNote}],
messages:[PlanNote], reentry?, deadline_risk?, open_worksheet_id?, review_mock_ids[]}`

- `review_mock_ids` links to closed exams with unfinished review or disputes. These
  links leave the next planned action available.
- `ready: false` = no knowledge base yet (then `next_action` is
  `{kind: "setup", setup: "build_knowledge"}`). `phase`, `days_remaining` and
  `next_action` are always sent (null when unknown or none).
- `time_available` is this course's minutes for today. `time_basis` says where
  they come from: `pinned` (an override), `learned` (the median minutes of the
  learner's last 14 study days on this course, from at least 3 days, and only
  when above the default), `default` (settings), `closed` (exam passed or today, or pinned to 0) or
  `empty` (nothing to plan). `minutes` = `time_available` minus work already done
  today.
- `next_action` is what Start opens, chosen by the server:
  `NextAction {kind: set|attempt|entry|setup, entry_id?, attempt_id?, mock_id?,
worksheet_id?, setup?, beyond_today}`.
  1. An open mock or worksheet (`set`) comes first, because exam conditions gate
     everything else.
  2. Then an open attempt (`attempt`).
  3. Then today's next entry (`entry`).
  4. Then the first keep-going entry beyond today's minutes (`entry`,
     `beyond_today: true`).

  `next_action` is populated whenever any ready work exists, and the plan is
  recomputed on every read.

- `waiting` is set exactly when `next_action` is null:
  `{code, until?, on?}`. `code` ∈:
  - `waiting_for_sleep`: a check counts only after a night's sleep, at `until`
    (UTC), which is still today.
  - `next_check`: the next check is due on `on`.
  - `paused`: pinned to 0 minutes; nothing new is offered, not even by keep going
    (open attempts stay in `pending`).
  - `needs_problems`, `exam_today`, `exam_passed`, `all_done`.
- `more_available` counts entries offered beyond today's minutes (see below).
- `reentry {days_away, concept_ids, remaining}`: back after at least 3 missed
  study days. A short uncued recall of the most decayed passed concepts comes
  first (`kind: "reentry"` entries, mode `review`). `remaining` lists those not
  yet attempted today.
- `deadline_risk {needed_minutes, capacity_minutes, proposal, unavoidable}`: the open work
  does not fit before the exam at the current time per day.
  `proposal {kind: add_minutes|deprioritise, minutes_per_day?, concept_ids,
accept: {method: "POST", path, body}}`. Sending `accept` as is applies the
  proposal in one tap: either a `set_course_minutes` pin or a `deprioritise`
  of the lowest-priority topics. The top topic is never dropped.
  `unavoidable: true` means the gap remains even after accepting (for example a
  single topic that needs more than 60 extra minutes a day): show that plainly;
  the proposal is still the largest valid step.
- `messages` are plan-wide notes, for example a shortfall based on the
  learner's observed pace, or a check that is held until after sleep.

## `EntryView`

`{entry_id, course_id, kind, mode, text: PlanNote, reason?, item_ids[], item_id?,
concept_ids[], concept_id?, attempt_ids[], attempt_id?, worked_example_item_id?,
est_minutes, hide_method_title, variant, due_on?, overdue_days?, check_phase?,
mastery_step?, pulled_forward, mock_id?, worksheet_id?, stage?}`

- `kind` ∈ `resume, review, reentry, learn, lesson, probe, mixed, placement,
mock, sealed_mock, error_review`. `mode` is the issue mode to send (null for
  `lesson`). Send `entry_id` to `POST /attempts` to issue the entry. This also
  works for keep-going entries.
- `text` replaces `label` and `public_reason`. With `hide_method_title`, the text
  is neutral ("Mixed problem 3") and `reason` (the planner's English audit
  reason) is omitted. Concept ids are still sent for navigation but must not
  be shown.
- `due_on` is a check's latest-by date. `check_phase` is `mastery` (one of two
  later-day checks; `mastery_step` 1 or 2) or `maintenance`.
  `pulled_forward: true` means the check is due later but is offered now,
  because its minimum delay (one night's sleep) already holds.
- A `resume` entry with `mock_id` or `worksheet_id` stands for a whole open
  set: open the set. A `resume` with
  `stage` ∈ `rate_confidence|reveal|self_mark|correct` is an answered attempt
  whose next step is the learner's (`attempt_id`). `item_id` is the entry's
  first item not yet attempted today.

## `POST /study/today/more`

`{course_id?, minutes: 1..600 = 30, timezone?}` → `{entries:[EntryView],
available}`. This is the keep-going list: the next entries beyond today's
minutes, about `minutes` of them and at least one while any are offered.
`available` counts the rest. It contains:

- mastery checks pulled forward
- further new topics
- mixed practice

It never contains a second check of a concept already checked today. Reading
the list changes nothing. Unknown or unbuilt course → 404.
