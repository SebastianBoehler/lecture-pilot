# Learning science for a standalone exam-prep tutor

Checked 13 December 2026. This is a targeted review, not a systematic one. I checked every citation's authors, venue and year against a publisher page, PubMed, arXiv or an author copy. Effect sizes marked "(secondary)" come from a citing source and still need checking against the paper's full text. I did not re-fetch a few classic references (Corbett & Anderson 1995; Piech et al. 2015; Chi & Wylie 2014; Doignon & Falmagne 1985; Kalyuga et al. 2003; Gentner, Loewenstein & Thompson 2003; Tse et al. 2007; Zimmerman 2002; Winne & Hadwin 1998), so verify their DOIs before publishing.

## 1. Already in repo notes

- **Retrieval and spacing:** Roediger & Karpicke 2006; Karpicke & Blunt 2011; Adesope et al. 2017; Agarwal et al. 2021; Cepeda et al. 2006; Pan & Rickard 2017 (reversed-direction transfer); Dunlosky et al. 2013.
- **Worked examples, feedback and active learning:** Atkinson, Renkl & Merrill 2003 (faded examples); Butler et al. 2013 (explanation feedback); Deslauriers et al. 2019 (students feel they learn less in active instruction while learning more).
- **Multimedia and media:** Mayer and Moreno's multimedia principles; animation (Berney & Bétrancourt; Ploetzner); Sailer & Homner 2020 (gamification).
- **Neuroscience:** retrieval fMRI (Wing et al. 2013); spacing and re-encoding (Zou et al. 2025); sleep and relearning (Mazza et al. 2016); curiosity (Gruber et al. 2014; Keller et al. 2024 interference); prediction (Brod et al. 2022); embodied physics (Kontra et al. 2015); multitasking (Sana et al. 2013); search inflating felt knowledge (Fisher et al. 2015).
- **Self-regulated learning (SRL):** Panadero 2017; Jansen et al. 2019; Martins van Jaarsveld et al. 2025.
- **AI tutoring:** Bastani et al. 2025; Kestin et al. 2025; Tutor CoPilot; the World Bank Nigeria trial; LearnLM/Eedi; Kosmyna, "Your Brain on ChatGPT" (preprint).
- **None of the following are in the repo yet:** FSRS and memory models, knowledge tracing, knowledge-space theory, interleaving, productive failure, expertise reversal, mastery learning, transfer, learning by teaching, the 2026 AI-tutor RCTs.

## 2. Findings by topic

### 2.1 Retrieval practice

- **Meta-analyses.** Testing beats restudy at about g = 0.50 (secondary) in Rowland 2014 ([Psychol Bull 140:1432](https://pubmed.ncbi.nlm.nih.gov/25150680/)). Adesope et al. 2017 report g ≈ 0.61–0.70 (secondary; check the full text) ([RER 87:659](https://doi.org/10.3102/0034654316689306)).
  - In classrooms, Yang et al. 2021 found g ≈ 0.50 across 222 studies and more than 48,000 students (secondary) ([Psychol Bull, 10.1037/bul0000309](https://www.pubmed.gov/33683913/)).
  - Moderators were corrective feedback, the match between test format and final exam, and treatment duration.
- **Transfer.** Retrieval practice transfers at about d ≈ 0.40 (secondary) in Pan & Rickard 2018 ([Psychol Bull 144:710](https://sc-pan.github.io/pdf/PR_2018.pdf)). Transfer was absent when none of their moderators was present: elaborated feedback, a high initial test score, and a close match between practice and final-test responses.
- **Feedback timing.** The evidence is mixed. Delayed feedback often helps retention on multiple-choice tests (Kulik & Kulik 1988; Smith & Kimball 2010, [ms](https://www.ou.edu/memorylab/pdfs/SmithKimball_2010_LearningFromFeedback_ms.pdf)). I found no 2022–2025 meta-analysis that settles the question.
- **Errors.** Prequestions show a specific effect of g = 0.54 across 97 effects, with only a weak general effect ([PB&R 2024, 31:411](https://link.springer.com/10.3758/s13421-021-01218-6)).
  - Unsuccessful retrieval attempts still help when feedback follows (Kornell, Hays & Bjork 2009, [PubMed](https://pubmed.ncbi.nlm.nih.gov/19751074/)).
  - A pretest outscored a posttest in Pan & Sana 2021 ([JEP:Applied](https://pubmed.ncbi.nlm.nih.gov/33793291/)).
  - Hypercorrection: high-confidence errors are corrected more readily after feedback, but they can return after a delay (Metcalfe 2017, _Annu Rev Psychol_ 68:465; [Butterfield & Metcalfe follow-up](https://pubmed.ncbi.nlm.nih.gov/21989771/)).
- **Successive relearning.** Learners retrieve each item to criterion in every one of several spaced sessions.
  - In a real course, it raised exam scores by about a letter grade, and retention held 24 days later (Rawson, Dunlosky & Sciartelli 2013, _Educ Psychol Rev_, [summary](https://www.unh.edu/teaching-learning-resource-hub/sites/default/files/media/2023-06/itow-successive-relearning-dunlosky-greve-badali-wissman-rawson.pdf)).
  - One correct recall in each of three sessions beat three correct recalls in one session, 68% vs 26% after a week (secondary) ([Curr Dir 2022](https://journals.sagepub.com/doi/full/10.1177/09637214221100484)).
  - The benefit disappeared when learners chose themselves when to drop cards from the deck.
  - For math procedures the effect was smaller: d = 0.28 ([s10648-020-09528-y](https://ifp.nyu.edu/2020/journal-article-abstracts/s10648-020-09528-y/)).
- **Attention.** Quizzes inserted into a recorded lecture reduced mind-wandering and improved learning (Szpunar, Khan & Schacter 2013, [PNAS 110:6313](https://pmc.ncbi.nlm.nih.gov/articles/PMC3631699)).
- **LecturePilot implication:**
  - Make free-recall or short-answer retrieval the default activity, followed by explanatory feedback.
  - Prefer the question formats the exam uses.
  - The system, not the learner, enforces the relearning criterion: one correct unaided recall per session across three or more spaced sessions.
  - Collect a confidence rating before feedback. Show high-confidence errors again within 1–2 days.

### 2.2 Spacing and scheduling

- **Spacing works, and the best gap scales with the exam distance.** Cepeda et al. 2006 synthesized 839 assessments ([Psychol Bull 132:354](https://pubmed.ncbi.nlm.nih.gov/16719566/)). The best gap between sessions grows with the retention interval, at about 10–20% of the interval per the authors' later summary.
  - In Cepeda et al. 2008, with more than 1,350 learners ([Psych Sci 19:1095](https://pubmed.ncbi.nlm.nih.gov/19076480/)), the best gap was about 20% of the delay for tests a few weeks away and about 5% for a test one year away. Retention fell off more gently when the gap was too long than when it was too short.
- **Expanding schedules have no advantage.** Spacing retrieval beats massing it (g = 0.74), but expanding intervals perform no better than uniform ones (g = 0.034) ([Latimier, Peyre & Ramus 2021, EPR 33](https://link.springer.com/10.1007/s10648-020-09572-8)).
- **Memory models used in practice:**
  - **Half-life regression** (Settles & Meeder, [ACL 2016](https://preview.aclanthology.org/landing_page/P16-1174)).
  - **SSP-MMC and the DSR model.** DSR tracks difficulty, stability and retrievability per item (Ye, Su & Cao, [KDD 2022, 10.1145/3534678.3539081](https://api.crossref.org/works/10.1145%2F3534678.3539081)); a journal version is Su et al., _IEEE TKDE_ 35(10), 2023.
  - **FSRS**, the open-source scheduler in Anki. The [open benchmark](https://expertium.github.io/Benchmark.html) covers about 350 million reviews. FSRS-6 beats SM-2 in 99.6% of collections. RWKV neural models beat FSRS, and all models have modest AUC. The benchmark author calls FSRS-7 the final version.
- **New in 2026.** Schill (arXiv [2610.10548](https://arxiv.org/abs/2610.10548), September 2026, preprint) presents an interpretable memory model about 80% smaller than the state of the art, with near-equal accuracy. It also warns that review logs produced by existing schedulers make extrapolation to new schedules hard.
- **Exam deadlines.** I found no peer-reviewed algorithm that optimizes a schedule for a fixed exam date. The evidence here is thin, so the approach in section 3 is a proposal.
- **LecturePilot implication:**
  - Use an FSRS-style per-concept memory state.
  - Schedule backward from the exam date rather than toward a stable long-term 90% retention target.
  - Use uniform or modestly expanding gaps. Don't hard-code 1-3-7-14.

### 2.3 Interleaving, examples, failure-first, explanation

- **Interleaving.** Overall g = 0.42 across 59 studies (Brunmair & Richter 2019, [Psychol Bull](https://pubmed.ncbi.nlm.nih.gov/31556629/)).
  - It is stronger when categories are similar to each other, when items within a category are dissimilar, and when material is complex.
  - It reverses for word lists (g = −0.39) and is risky for expository text.
  - In a 7th-grade math cluster RCT with 54 classes, interleaved problem types gave d = 0.83 (61% vs 38%) a month later (Rohrer et al. 2020, _J Educ Psychol_ 112:40, [WWC](https://ies.ed.gov/ncee/wwc/Study/88770)).
- **Worked examples.** g = 0.48 in math (Barbieri et al. 2023, [EPR 35:11](https://link.springer.com/content/pdf/10.1007/s10648-023-09745-1.pdf)). Adding self-explanation prompts to worked examples had a negative moderator effect in that analysis.
- **Expertise reversal.** Tetzlaff et al. 2025 found the effect across 60 studies and about 6,000 learners (_Learning & Instruction_ 98:102142, [copy](https://d-nb.info/1398457086/34)).
  - Support helps novices more than its removal helps experts.
  - The effect is strongest in higher education.
- **Productive failure.** Problem-solving before instruction gave g = 0.36, and g = 0.37–0.58 when implemented faithfully to productive-failure principles (Sinha & Kapur 2021, _RER_ 91:761, [record](https://www.x-mol.com/paper/1406031499744456704)).
- **Self-explanation.** Prompted self-explanation helps; interrogative prompts gave g ≈ 0.56 (Bisra et al. 2018, [EPR 30:703](https://doi.org/10.1007/s10648-018-9434-x)). I could not confirm the overall g.
- **Concept maps.** Overall g = 0.58; creating a map gave g = 0.72, studying one g = 0.43 (Schroeder et al. 2018, [EPR 30:431](https://link.springer.com/doi/10.1007/s10648-017-9403-9)).
- **Generation effect.** About d = 0.40 (secondary) (Bertsch et al. 2007, [Mem Cogn 35:201](https://pubmed.ncbi.nlm.nih.gov/17645161/)).
- **Elaborative interrogation.** Dunlosky et al. 2013 rated it "moderate" utility (already in the repo).
- **LecturePilot implication:**
  - Interleave only after each concept has been acquired once, and only across confusable exam problem types.
  - Give novices worked examples, then fade them as knowledge tracing reports growing mastery.
  - Offer a problem-first opening only for conceptual topics with a strong prerequisite base.

### 2.4 Mastery learning and knowledge tracing

- **Mastery learning.** Kulik, Kulik & Bangert-Drowns 1990 report positive exam effects across 108 evaluations, about 0.5 SD (secondary) ([RER 60:265](https://www.academia.edu/81783373/Effectiveness_of_Mastery_Learning_Programs_A_Meta_Analysis)).
  - Slavin's 1987 critique found smaller effects on standardized measures ([pdf](https://Www.Gwern.net/doc/psychology/1987-slavin.pdf)).
- **Tutoring.** Bloom's "2 sigma" is not reproduced: tutoring RCTs average 0.37 SD, and none of 96 studies reached 2 SD (Nickow, Oreopoulos & Quan, [NBER w27476](https://www.nber.org/papers/w27476)). Effects shrink as programs scale (Kraft et al., [EdWP](https://edworkingpapers.com/sites/default/files/ai24-1031.pdf)).
  - Step-based tutoring systems reach d ≈ 0.76, close to human tutors at about 0.79 (VanLehn 2011, _Educ Psychol_ 46:197, [ERIC](https://eric.ed.gov/?id=EJ946764)).
- **Knowledge-tracing models:**
  - **BKT** (Corbett & Anderson 1995) and **Elo** (Pelánek 2016, [C&E 98:169](https://www.fi.muni.cz/~xpelanek/publications/CAE-elo.pdf)) are simple and robust.
  - Gervet et al. 2020 ([JEDM 12(3)](https://jedm.educationaldatamining.org/index.php/JEDM/article/view/451)) found feature-rich logistic regression best at moderate data sizes, deep KT best only with large data, and BKT trailing both.
  - **ALEKS and knowledge-space theory:** outcome evidence is quasi-experimental and partly vendor-linked ([Baker et al.](https://learninganalytics.upenn.edu/ryanbaker/LAK18-Shirin-PSM-FINAL.pdf)).
- **LLM-based knowledge tracing, new in 2026.** Lee & Park (arXiv [2610.11135](https://arxiv.org/abs/2610.11135), October 2026, preprint) ran an off-the-shelf LLM with zero target-platform learners.
  - It reached a mean AUC of .706, above 28 deep KT models trained on 8 learners (.689).
  - Supervised KT caught up at 64–128 learners.
  - The gain was specific to one LLM; three others did worse.
  - **Implication:** a single-learner app has a permanent cold-start problem. LLM priors plus a simple parametric model is the right regime.
- **Prerequisite graphs from course materials.**
  - InstructKG builds instructor-aligned prerequisite and part-of graphs directly from lecture materials (arXiv [2602.17111](https://arxiv.org/abs/2602.17111)).
  - A GPT-4 run on a 26-lecture graduate AI course produced 54 topic nodes and 47 prerequisite edges. It discarded bidirectional or ambiguous edges (arXiv [2606.10736](https://arxiv.org/pdf/2606.10736)). Both are preprints with small evaluations.
- **LecturePilot implication:**
  - Per concept, keep two separate quantities: _acquired_ (BKT/Elo-style probability) and _retained_ (FSRS stability).
  - Seed the priors from an LLM judgment and the diagnostic test.
  - Gate a concept on its prerequisites by acquisition, not retention.

### 2.5 Transfer

- **Transfer distance.** Barnett & Ceci 2002 classify how far a transfer is along content and context dimensions ([Psychol Bull 128:612](https://pubmed.ncbi.nlm.nih.gov/12081085/)).
  - Far transfer from general training is near zero in well-controlled studies (Sala & Gobet 2017, [Curr Dir 26:515](https://pmc.ncbi.nlm.nih.gov/articles/PMC5724589)).
- **Case comparison.** Comparing cases yields d ≈ 0.50 (Alfieri, Nokes-Malach & Schunn 2013, _Educ Psychol_ 48:87, [pdf](https://www.lrdc.pitt.edu/Schunn/papers/ContrastingCasesMeta-AlfieriEtAl2013.pdf)).
  - It works better when the principle is given after the comparison.
  - Comparing two examples ("analogical encoding") supports schema abstraction (Gentner, Loewenstein & Thompson 2003).
- **LecturePilot implication:**
  - Exam transfer is mostly _near-to-medium_: the same principle on a new surface, in a new format.
  - Build transfer items as varied surface cases with the same deep structure, plus "which principle applies?" discrimination items.
  - The repo already finds that changing only the numbers in a task is insufficient.

### 2.6 Self-regulated learning and metacognition

- **SRL support in digital environments:**
  - SRL scaffolds in computer-based environments: d = 0.44 (secondary) (Zheng 2016).
  - Prompts: d = 0.39 across 68 experiments (Thomann & Deutscher 2025, [summary](https://www.edtech.tum.de/?p=2940)).
  - SRL training for university students: g = 0.38 (Theobald 2021).
  - Monitoring tools: d = 0.42 on achievement ([EPR 2023](https://link.springer.com/article/10.1007/s10648-023-09718-4)).
- **Generative AI and metacognition.** In a randomized study of 117 students, the ChatGPT group improved its essay scores but did not differ in knowledge gain or transfer. It also showed less metacognitive activity (Fan et al., _BJET_ 56(2):489, 2025, [arXiv 2412.09315](https://arxiv.org/abs/2412.09315)).
  - A 2026 experiment found that a brief reflection prompt reduced acceptance of wrong AI advice and improved awareness calibration, in short bounded tasks ([Frontiers Psychol 2026](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2026.1926110/full)).
  - A 2026 school RCT with 371 students tested GenAI aimed at motivation versus learning strategies ([EPR 38:42](https://link.springer.com/content/pdf/10.1007/s10648-026-10133-8.pdf)). I could not access its outcomes.
- **LecturePilot implication:**
  - Ask for a judgment of learning or confidence before each answer.
  - Show a running calibration gap, predicted vs actual, per topic.
  - Make "plan today / review what went wrong" a 30-second step, not a chat.
  - Default to hints first; never give full solutions before an attempt (consistent with Bastani).

### 2.7 Neuroscience (only well-supported translations)

- **Sleep.** Sleep deprivation before learning: g = 0.62; after learning: g = 0.28. Both survive bias correction (Newbury et al. 2021, [Psychol Bull 147:1215](https://pmc.ncbi.nlm.nih.gov/articles/PMC8893218/)).
  - **Implication:** spread study across days, and never schedule an all-nighter plan.
- **Complementary learning systems.** Neocortical integration is faster for schema-consistent material (Kumaran, Hassabis & McClelland 2016, [TiCS 20:512](https://web.stanford.edu/~jlmcc/papers/KumaranHassabisMcClelland16FinalMS.pdf); Tse et al. 2007).
  - **Implication:** prerequisite ordering and explicit links to known concepts are mechanistically sensible.
- **Prediction error and curiosity.** Prediction error, hypercorrection and curiosity support learning of the _target_ information. Curiosity can harm memory for nearby unrelated facts (in repo: Gruber 2014; Keller 2024).
- **Neuromyths to exclude:** learning-styles matching (Pashler et al. 2008, [PSPI 9:105](https://pubmed.ncbi.nlm.nih.gov/26162104/)); "brain-type" personalization; EEG or engagement as a mastery signal.

### 2.8 Motivation and engagement

- **Gamification.** Sailer & Homner 2020 ([EPR 32:77](https://link.springer.com/article/10.1007/s10648-019-09498-w)) found:
  - cognitive outcomes g = .49, stable in rigorous studies;
  - motivational outcomes g = .36;
  - behavioral outcomes g = .25.
- **Self-determination theory.** Intrinsic motivation and identified regulation predict success and persistence; external regulation predicts lower well-being (Howard et al. 2021, [PPS 16:1300](https://pmc.ncbi.nlm.nih.gov/articles/PMC8935530)).
- **Growth mindset.** Intervention effects on achievement are small and contested (Macnamara & Burgoyne 2023 vs Burnette et al. 2023, [reply](https://pmc.ncbi.nlm.nih.gov/articles/PMC10495100/)). Do not build on it.
- **Streaks.** In an RCT with about 60,000 students, highlighting streaks raised usage intensity. Test-score gains rest on a 1,500-student endline (Aulagnon, Cristia, Cueto & Malamud, _Econ Educ Rev_ 109:102721, 2025, [NBER w34173](https://www.nber.org/papers/w34173)).
- **Learning by teaching.** Teaching after studying works only when learners expect to teach: g = 0.48 with that expectancy, null without it, 0.27 overall (Kobayashi 2024, [EPR, 10.1007/s10648-024-09871-4](https://x-mol.com/paper/1763030854519197696)).
- **Simulations.** g ≈ 0.69 vs comparable instruction in K-12 STEM, with fragmentary reporting (D'Angelo et al. 2014, [SRI](https://www.sri.com/publication/education-learning-pubs/stem-and-computer-science-pubs/simulations-for-stem-learning-systematic-review-and-meta-analysis-full-report/)).
- **Parsons problems.** Mainly an efficiency benefit at similar learning (Ericson et al. 2022 ITiCSE review, [pdf](https://acris.aalto.fi/ws/portalfiles/portal/131069230/Parsons_Problems_and_Beyond_-_Systematic_Literature_Review_and_Empirical_Study_Designs_.pdf)).
- **LecturePilot implication:**
  - Use progress toward the exam (predicted score per topic) as the core motivator.
  - An optional study streak is fine.
  - No points or badges detached from learning.

### Recent AI-tutoring RCTs (last months of 2026)

- **Liu et al., University of Maryland** ([EdWP 26-1598](https://edworkingpapers.com/ai26-1598), October 2026): 2,379 students. Within-course access to a course-integrated AI tutor _reduced_ final grades by 0.37 SD and LMS participation by 0.90 SD. Losses were larger for first-generation students.
- **Li et al.** ([arXiv 2611.19099](https://arxiv.org/abs/2611.19099), 14 November 2026): a preregistered RCT with about 7,200 students at 19 universities. Instructor-designed AI improved scores on proctored, in-person exams, with engagement and satisfaction unchanged. A search snippet of the PDF reports +0.26 SD at the class level and +0.32 SD at the student level; the abstract does not.
- **Takeaway:** design, not AI access, decides the sign of the effect. A standalone tutor needs to show that it raises _unaided_ performance.

## 3. Proposed exam-prep loop for an exam in N days

Inputs: the uploaded materials, the exam date T, a daily budget of B minutes, and past exams if available.

1. **Map the material.**
   - The LLM extracts concepts, prerequisite edges and exam-weight w_i, from past-paper frequency, slide emphasis and the syllabus.
   - Drop ambiguous or cyclic edges, as in the arXiv 2606.10736 approach.
   - Show the learner the map to edit.
2. **Diagnose (15–25 minutes).**
   - Run an adaptive placement test on the graph: choose the item that maximally splits the posterior over knowledge states (a knowledge-space-theory surmise relation).
   - Correct on B implies likely mastery of B's prerequisites; wrong on A lowers belief in A's dependents.
   - Collect confidence with every answer. Seed per-concept acquisition with LLM prior plus responses.
3. **Sequence.** Take a topological order over un-acquired concepts, prioritized by w_i × (1 − p_acquired) × (how many downstream concepts it unlocks).
4. **Teach each concept:**
   - an optional prequestion or prediction;
   - a worked example, faded to a completion problem and then an independent problem as acquisition rises;
   - one self-explanation or "why this step?" prompt at the principle, not every step;
   - a comparison of two cases for confusable principles.
5. **Retrieve with feedback.**
   - Unaided free-response attempt, confidence rating, explanatory feedback, retry.
   - Count a concept as acquired at P(L) ≥ 0.95 _and_ one unaided correct answer on a fresh item.
6. **Space and interleave.**
   - Successive relearning per concept: one unaided correct answer per session, in at least 3 sessions before T.
   - Review sets mix confusable problem types.
7. **Transfer tasks.** New surface cases with the same deep structure, discrimination items, and exam-format items.
8. **Mock exam** at about T − 3 days, timed and unaided. Repeat for weak topics at T − 1 day.
9. **Calibrate.**
   - Before the mock, the learner predicts a score per topic.
   - Afterward, show the predicted vs actual gap and reallocate the remaining days.

**Scheduling math.** This is a proposal and untested.

- **Forgetting curve per concept, FSRS-4.5/5 form:**

  R(t) = (1 + F·t/S)^C, with C = −0.5 and F = 19/81, so that R(S) = 0.9.

  The interval that reaches a target retention r is:

  t(r) = (S/F)·(r^(1/C) − 1).

  For r = 0.9 this gives t = S. For r = 0.95 it gives about 0.46·S. FSRS-6 learns the decay exponent; fit it once a learner has enough reviews.

- **Stability update after a successful review:** S′ = S·(1 + g(D, S, R)). Growth g is larger when R at the moment of review is lower, which is the spacing effect. A lapse resets S to a small value.
- **Exam deadline objective:** maximize Σ_i w_i·R_i(T) subject to Σ(review minutes per day) ≤ B. Greedy daily rule:
  1. For each concept due or near-due, compute gain_i = w_i·[R_i(T | review today) − R_i(T | no review)] ÷ expected minutes.
  2. Pick the concepts with the highest gain until the budget is spent.
  3. Interleave the picks.
- **Hard constraints:**
  - (a) Each concept gets its last successful review in the window [T − 3, T − 1] days, so that sleep-dependent consolidation happens before the exam.
  - (b) Gaps follow Cepeda's ratio: next gap ≈ 0.1–0.2 × (days to T) for N ≤ 30. Examples: N = 14 gives gaps of about 1.5–3 days; N = 5 gives daily sessions.
  - (c) At least 3 spaced sessions per acquired concept when N ≥ 4. If N < 4, use 2 sessions with a night of sleep between them.
- **Target retention rises toward the exam:** use r_target = 0.85 when T is more than 14 days away, 0.9 at 7–14 days, and 0.95 in the final 3 days.
- **New material vs review.** New learning is gated so that projected Σ w_i·R_i(T) does not fall. When the backlog of reviews exceeds about 60% of B, stop introducing new concepts. Then tell the learner honestly which low-weight topics will be triaged.

## 4. Interactive components ranked by evidence strength

1. **Retrieval quiz with confidence and explanatory feedback.** Uses the exam's question formats. Evidence: Rowland, Adesope, Yang, Pan & Rickard; hypercorrection.
2. **Successive-relearning deck,** with the criterion enforced by the system. Evidence: Rawson et al. 2013 and 2018.
3. **Interleaved "which method?" sets** for confusable problem types. Evidence: Brunmair & Richter; Rohrer 2020, d = 0.83.
4. **Faded worked example and completion problem,** with fading driven by knowledge tracing. Evidence: Barbieri 2023, g = 0.48; Atkinson 2003; Tetzlaff 2025 expertise reversal.
5. **Timed mock exam with a per-topic calibration report.** Evidence: testing-effect transfer moderators; SRL monitoring tools, d = 0.42.
6. **Predict-then-reveal or prequestion card** before a section. Evidence: prequestion meta-analysis, g = 0.54 for the specific effect; Brod 2022.
7. **Build-a-concept-map** that the learner drags, compared against the LLM's prerequisite map. Evidence: Schroeder 2018, g = 0.72 for constructing.
8. **Compare-two-cases panel:** two worked problems side by side, "what is the same?", then the principle. Evidence: Alfieri 2013, d ≈ 0.50.
9. **Self-explanation prompt at the key step,** typed or spoken. Evidence: Bisra 2018. Use sparingly given the Barbieri moderator.
10. **Teach-the-AI:** the learner explains to a confused "student" agent, announced in advance. Evidence: Kobayashi 2024, g = 0.48 with teaching expectancy.
11. **Problem-first productive-failure opener** for conceptual topics. Evidence: Sinha & Kapur 2021, g = 0.36–0.58. Conditional on a solid prerequisite base and faithful design.
12. **Parameter-manipulation simulation, Parsons problem or drag-to-order derivation.** Evidence is moderate (simulations: SRI, K-12) or mainly about efficiency (Parsons). Always require an explanation afterward.
13. **Optional extra: study streak and reminders.** They help usage, not learning directly (Aulagnon et al. 2025).

**Main evidence gaps:**

- No peer-reviewed deadline-aware spacing optimizer.
- LLM knowledge tracing and prerequisite extraction are recent preprints.
- Mastery-learning effect sizes are old and partly second-hand.
- The 2026 AI-tutor RCTs disagree on the direction of the effect.
- No cited study tests LecturePilot itself.
