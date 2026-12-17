# Course ingestion

Implements [study core](study-core.md) §5: every uploaded file becomes per-page extraction,
material roles, a sealed past exam, an item bank and a concept graph, stored as a versioned
`KnowledgeSnapshot`. Code lives in `apps/api/src/lecturepilot/study/ingest/`. HTTP routes are in
[study API](study-api.md); they call the service API below.

## Workflow

A fixed sequence of structured, tool-free model calls. Each call's validated output is saved
as an artifact keyed by step, prompt version and every input that shaped it, so a re-run after
a crash or after adding files only performs missing calls.

| Step          | Unit                                                                     | Model call                                                                                                                                                                                                                                                                                                                                                          |
| ------------- | ------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1 extract     | file                                                                     | none: PyMuPDF text (reading order) + PNG ≤110 dpi per page; images as one page; text, code and notebooks as lossless text pages; TeX via the isolated compiler; Office via the configured converter service or a bounded local MarkItDown worker                                                                                                                    |
| 2 role        | file                                                                     | `role`: role, pairing and detected date from path, first pages (page 1 image when text is thin); question lists are exercise sheets, a past exam must present itself as one                                                                                                                                                                                         |
| 3 seal        | course                                                                   | none: ≥2 past exams seal the most recent (detected date, else filename year, else path order); 1 leaves the decision pending and quarantines that exam as sealed until the owner decides; paired solutions follow their exam                                                                                                                                        |
| 4a tasks      | page window (≤4 pages, ≤40k chars, 1 page before and 2 after as context) | `tasks`: verbatim, self-contained stems (shared setup such as a corpus copied into each task that uses it; a back-reference to an earlier task gets its referent in square brackets; exam protocols restated as direct questions; prompt `tasks-v4`), subparts, choices, points, form, page span, per-page coverage                                                 |
| 4b solutions  | window of the paired solution                                            | `solutions`: verbatim references per task label, MCQ key, numeric answer; a numeric answer's unit (`answer_unit`) and one final expression (`final_expression`, plain calculator syntax); for ordering tasks the correct `step_order` permutation of the printed labels (prompt `solutions-v3`; an ordering item without a valid permutation becomes free response) |
| 4c criteria   | item                                                                     | `criteria` (`criteria-v2`): idea units summing to the item's points, from the reference or (flagged as `generated`, `criteria-unreferenced-v3`) from the task, its own source pages, the course title and the course abbreviations it uses, each with `check` (`result`/`reasoning`), `facet` and `required`                                                        |
| 5a candidates | teaching window (≤6 pages)                                               | `candidates` (`candidates-v2`): concepts of about one textbook subsection, with emphasis and verbatim anchor quotes, per-page coverage; course organisation and contents pages yield none                                                                                                                                                                           |
| 5b merge      | ≤120 new candidates                                                      | `merge` (`merge-v2`): attach to existing concepts or create new ones, folding examples and special cases into their concept; ids stay stable                                                                                                                                                                                                                        |
| 5c edges      | concept list                                                             | `edges`: every concept answered (batches of 40, list in teaching order), prerequisites and confusables; backward edges first, then deterministic DAG check                                                                                                                                                                                                          |
| 5d tag        | ≤10 items                                                                | `tag`: 1–3 concepts per item from visible text plus the course abbreviations it uses; a rejected batch is retried item by item                                                                                                                                                                                                                                      |
| 5e ground     | open authentic item with generated criteria                              | `ground` (`ground-v1`): the draft criteria checked against the open teaching pages anchored to the item's tagged concepts; the course's definitions, terms and notation win; sealed items are never grounded; a failed call keeps the draft                                                                                                                         |
| 6 gaps        | concept with fewer than 4 items or 2 applied ones                        | `gaps`, one `gap-critic`, at most one `gap-repair`                                                                                                                                                                                                                                                                                                                  |

Course abbreviations (`glossary.py`) are read deterministically from open concept sources, never
sealed material: a definition such as `Verteilungsdichtefunktion (VDF)` lets criteria and tag calls
expand a bare `VDF` in a stem. Anchor quotes match when 80% of their tokens occur in a window of
about twice their length on the cited page, after folding doubled math glyphs and splitting letters
from digits.

Criteria keep math inside `\( \)` (or `$ $`, `\[ \]`), because the app renders LaTeX only there; a
criterion with a bare `\frac` or `p_{ij}` is sent back to the model. Saved criteria are checked
against this rule on every run and redone when a model is available, so only affected items cost a
call. Offline rebuilds, or a failed redo, keep a saved criterion only when it passes every other
check (point total, required criterion, non-empty text).

Every structured call rejects garbled math in any string of its output (`notation.garbled`): a
C0 control character other than a newline (a JSON escape that ate a command's backslash, such as
U+000C from `\frac` or a stray U+0005 before `Omega`; a tab only as line indentation, `\r` only
before `\n`) or an even run of backslashes before a math command or `(`/`)` (`\\cap`). The finding
tells the model to write commands with one backslash. Saved tasks, solutions, criteria, grounded
criteria and gap repairs are re-checked on every run and only failing ones are redone; a garbled
gap item gets the usual one repair. An item whose text is still garbled (offline, or a failed
redo) is never published: assembly excludes it with the reason `garbled notation`.

Deterministic steps between calls: label join of tasks and solutions, near-duplicate families
(3-gram Jaccard ≥0.7), fuzzy anchor validation (≥80% of quote tokens in one window of the
cited page), DAG quarantine of cycle-closing edges with the cycle as reason, exam weights,
gap checks (anchors cite provided excerpts, criterion points sum to item points, MCQ has one
key among ≥2 distinct choices, numeric answers parse) and item revisions.

**Item supply** (`gap_checks.py`). Every concept should hold 4 items, 2 of them applied: a
first problem, a one-sleep check, a delayed check and a spare after a miss. A concept short of
that gets one fixed generated set (2 recall/explain, 2 applied, written by the authoring tier
and checked by the review tier); only the slots it still lacks are used, so a later authentic
item retires a generated one instead of regenerating the set.

Concept titles and summaries (candidates, merge) and generated items (gaps, repair) are written in
the course language whatever the source's language, with an established source term once in
parentheses; the language is part of their artifact keys. Task stems stay verbatim.

A call whose structured answer is cut off at its output token limit is retried once with four
times the budget (at most 32,000 tokens); a second cut-off fails that call clearly.

**Rubrics** (`rubric.py`). Criterion ids are digests of the whitespace-normalised text (case kept: `mW` is not `MW`; `c-<sha256[:10]>`),
so an unchanged rubric keeps its ids and a changed meaning gets a new id; stored items keep
their positional ids. Model metadata is checked against the form: only keyed forms (choice,
number, expression, order) keep `result` criteria, each form admits only the facets it can
show (else the form's default facet), a final expression the bounded math parser cannot
read is dropped (never `sympify` or `eval` on text), an unreadable reference unit is kept
and defers its result criterion to the grader (a bare number never passes), and a rubric with no
required criterion counts every criterion as required. Generated gap items
(`gaps-v3`) carry the same metadata.

**Coverage.** Every window must list each owned page with item, solution or concept labels or
a no-item reason; otherwise the output is rejected. `materials.json` stores the coverage per
file and step, and the status records `pages_extracted` against `page_count`.

**Sealing.** Role classification is the only call that sees every file. If any role call
fails, the job stops before any other call. After the decision a guard refuses any request
whose text contains a sealed page line (lines shared with open files are ignored) or whose
images match a sealed page. A sealed paper and its paired solution are item-extracted only
in isolated calls (`sealed_extraction.py`): steps `sealed-tasks`, `sealed-solutions`,
`sealed-criteria` and one `sealed-tag` call per paper (its items plus the concept list), with
their own artifacts and usage stages, behind a guard that refuses any open page line or image.
Artifacts saved while the paper was still open are reused. Sealed files are never
concept-extracted; their items keep status `sealed` and stay out of lessons, gap items, the
tutor, search, exam weights and planner priorities until the sealed mock. A single past exam
awaiting the owner's seal decision is handled exactly like a sealed one meanwhile.

**Exam weights.** Past-exam points normalised per paper and averaged over papers; else the
share of exercise items; else source emphasis; else uniform. Lower bases are scaled by 0.5,
0.25 and 0.1 so examined concepts rank first. This is a heuristic.

**Gap items.** Only for concepts with fewer than two active authentic items or none applied.
Grounded in up to four anchored pages (never solutions or sealed files). Items failing the
deterministic checks or the critic get one stateless repair; the repair is checked again
deterministically but not re-reviewed. Remaining failures are hidden and reported with
content-free reasons.

## Storage

```txt
courses/<id>/knowledge/
  materials.json            # Material records, seal state, coverage per file and step
  pages/<digest>/{manifest.json, 00001.txt, 00001.png, ...}
  revision.json             # v2 graph, notes, private items, history and prompt versions
  overrides.json            # owner decisions
  ingest/{status.json, report.json, concept-state.json, artifacts/<step>/<key>.json}
courses/<id>/source/normalized/ingest/   # compiled TeX PDFs
```

`revision.json` is written last, so readers never see half a snapshot. An item's revision
changes only when what a learner attempts changes (stem, choices, points, reference or
criteria); tags, family, anchors and status update in place. Superseded and removed revisions
stay in `item_history` and follow concept merges. A build reads v1 separate concept and
item files and publishes v2 by atomic replacement. The old files remain unused after that.
Material seals are read separately so new restrictions apply even if a build fails.

For an authentic task tagged with multiple topics, one cached utility call maps rubric
criteria to topics after grounding. A joint criterion can test all tagged topics. Sealed
papers use the isolated tagging runner. An invalid map excludes the task and records the
error. Offline owner edits retain an existing matching rubric without a provider call.

## Service API

`IngestionService(layout, model_factory, app=None)` in `study/ingest/service.py`:

```python
async start_ingestion(course_id) -> IngestStatus      # background job in a generation slot
async wait(course_id) -> IngestStatus
async ingestion_status(course_id) -> IngestStatus     # per step: calls, cached, tokens, errors
async knowledge_snapshot(course_id) -> KnowledgeSnapshot | None   # server-side only
async public_knowledge(course_id) -> PublicKnowledge  # ItemPublicView only; no sealed data
async set_material_role(course_id, path, role, pairs_with=None) -> IngestStatus
async set_seal(course_id, path, sealed) -> IngestStatus
async flag_item(course_id, item_id, reason) -> IngestStatus
async rename_concept(course_id, concept_id, title) -> IngestStatus
async merge_concepts(course_id, source_id, into_id) -> IngestStatus
async set_not_examined(course_id, concept_id, not_examined) -> IngestStatus  # weight 0
```

Owner edits write `overrides.json` and immediately rebuild the snapshot from saved artifacts
without model calls; `stale` tells the UI that another `start_ingestion` is needed for work
that requires the model. Uploading a new or changed file, or deleting one, after a build
also sets `stale`; a build keeps it set when the uploads folder changed while it ran. An edit that could unseal a file (unsealing it, or changing a sealed
file's role or pairing) takes a `guard` that the route uses to check and write under the
course lock; it is refused while a sealed mock is open or planned today. A paid call's result
is saved even when a failing sibling unit cancels the call, so a resumed run never pays twice.
Each step left `pending` or `running` at the end of a run (including `sealed-*`) is closed.
`has_live_job(course_id)` lets the API report a status file that still says `running` after a
restart as `interrupted`; concurrent starts share one job. `visibility.visible_page_text` serves page text for lessons, search
and tutor tools and refuses sealed and solution files.

Production uses `NativeIngestModel(settings, recorder)`, which sends instructions, course
context, a cache point, the call prompt and page PNGs through the metered gateway
(`ingest.<step>` in `model-usage.jsonl`). Utility calls (`role`, `criteria`, `tag`) honour
`LECTUREPILOT_UTILITY_MODEL`; generated items and their repair use the authoring tier, their
critic the review tier (see [Model routing](models.md)).

## Live smoke run

```bash
PYTHONPATH=apps/api/src python scripts/ingest_smoke.py local-course-materials/<course> \
  --workspace .lecturepilot-smoke --price-in <usd/Mtok> --price-out <usd/Mtok>
```

It prints per-file coverage, counts and per-step calls and tokens, never course text. It is
not part of CI.
