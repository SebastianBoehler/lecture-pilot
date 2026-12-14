# Model routing

Every model call belongs to a tier. The base model (`LECTUREPILOT_MODEL`) runs everything
that has no tier; `llm/providers.ROUTES` maps each tier to a model and a reasoning effort
for that base model. Routes are chosen by measurement: the cheapest configuration that
passes the task's quality bar on a real course. An environment variable overrides a tier:
`LECTUREPILOT_<TIER>_MODEL` and `LECTUREPILOT_<TIER>_EFFORT`.

| Tier        | Calls                                               |
| ----------- | --------------------------------------------------- |
| `grading`   | rubric grading of a committed answer                |
| `authoring` | lessons and their one repair                        |
| `review`    | the check of every lesson (gpt-6.3-astra, medium)   |
| `critic`    | the generated-item gap critic                       |
| `utility`   | roles, criteria, grounding, tagging, hints, posters |
| (base)      | extraction, concepts, edges, tutor and the rest     |

## Benchmarks

Both scripts are opt-in, cost money and never run in CI. They read one course from the
workspace and write everything under `tmp/` (gitignored); course text never enters the
repository or the usage log.

**Grading** (`scripts/benchmark_grading.py`). A strong author model writes five answers per
sampled item, each to a plan: full, sloppy (typed in a hurry), one criterion omitted, one
criterion stated as a typical misconception, and surface (right terms, nothing correct). The
plan fixes the gold verdict of every criterion; criteria that two or more graders contradict
are listed for adjudication (`adjudicated.json`). Each configuration grades every answer
through the production grader call. QA: false credit (met where gold is unmet) ≤ 2 %,
missed credit ≤ 10 %, no failures and, if judged, ≥ 90 % of correction hints naming the
real error.

**Lessons** (`scripts/benchmark_lessons.py`). Lessons for the first topics in the course's
teaching order plus a random spread, written by each configuration through the production
lesson call. A strong judge reads each next to the course pages it was written from and lists
critical problems (false, or contradicting the course) and minor ones (notation, unexplained
prerequisites, too advanced). QA: ≤ 5 % of lessons with a critical problem.

## Results

Course: one German university course on probability and simulation, 2026-12-15, OpenAI list
prices.

Grading, 24 items × 5 answers = 120 grades per configuration (505 criterion verdicts, one
gold label adjudicated). `teach`: the grader sees the course's teaching pages.

| Configuration             | False credit | Missed credit | Hint ok | $ / grade |
| ------------------------- | -----------: | ------------: | ------: | --------: |
| gpt-5.6-luna low          |        2.0 % |        12.9 % |       – |    0.0006 |
| gpt-6-luna low            |        4.1 % |         3.9 % |       – |    0.0002 |
| gpt-6-luna low, teach     |        1.4 % |         3.6 % |       – |    0.0002 |
| gpt-6-luna medium, teach  |        2.0 % |         3.1 % |       – |    0.0003 |
| gpt-6.1-terra low, teach  |          0 % |         0.3 % |    98 % |    0.0023 |
| gpt-6.2-sol low           |          0 % |         0.3 % |   100 % |    0.0047 |
| gpt-6.2-sol low, teach    |          0 % |         0.3 % |    98 % |    0.0049 |
| gpt-6.2-sol medium, teach |          0 % |         0.3 % |   100 % |    0.0052 |
| gpt-6.3-astra low, teach  |        0.7 % |           0 % |    98 % |    0.0326 |

The one hint judged wrong for terra and sol is on the adjudicated label (the hint asked for
an idea the answer did state). The teaching pages halve luna's false credit; sol is exact
with or without them, and they stay on for items without a reference solution.

Grading routes to gpt-6.2-sol at low effort with the teaching pages. luna with the pages
just passes the verdict bar but still credits 1 in 70 wrong ideas; terra ties sol on this
set; sol is kept for the margin, because real answers (photos of handwriting, mixed
notation) are harder than constructed ones and the difference is about $0.003 per grade.
The run also found that a quote of display math (`\[…\]`) given as inline math (`\(…\)`)
failed to locate, withholding credit from correct answers; quotes now match regardless of
math delimiters.

Lessons, 16 topics per configuration; share of lessons with a critical problem:

| Configuration      | Critical | Minor / lesson | $ / lesson |
| ------------------ | -------: | -------------: | ---------: |
| gpt-5.6-luna low   |     88 % |            1.1 |     0.0036 |
| gpt-6-luna low     |     50 % |            1.4 |     0.0013 |
| gpt-6-luna medium  |     56 % |            1.1 |     0.0017 |
| gpt-6.1-terra low  |     31 % |            1.1 |     0.0119 |
| gpt-6.2-sol low    |     19 % |            0.8 |     0.0262 |
| gpt-6.2-sol medium |     19 % |            0.6 |     0.0331 |
| gpt-6.3-astra low  |     19 % |            1.0 |     0.1795 |

No configuration meets the 5 % bar; quality plateaus at sol. The remaining critical findings
are mostly omitted edge conditions (p > 0, "disjoint" as the only sufficient condition) and
occasional inconsistent worked numbers. Lessons route to gpt-6.2-sol at low effort, and every
lesson is checked by gpt-6.3-astra (the benchmark's judge, medium effort) and repaired once
when the check finds a critical problem (`study_api/lesson_review.py`). On the 16 sol
lessons the check flagged 8; after one repair the judge found a critical problem in none
(0 %, minor 0.7 per lesson), for about $0.05 per lesson. The checker and judge are the
same model, so this is an upper bound on what an independent reviewer would find fixed.

The base model is gpt-6-luna: on both tasks it beats gpt-5.6-luna at half the price. Tiers
not benchmarked yet (utility, critic, tutor, ingestion) run on it.
