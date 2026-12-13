# AI tutoring literature update for LecturePilot (checked 2026-12-13)

Scope: newest AI/LLM tutoring evidence relevant to a standalone, open-source tutor that ingests a learner's own course materials and prepares them for university exams. Every item below was opened at its primary listing (arXiv abstract/HTML, publisher/RePEc record, or the report PDF) unless marked otherwise. "Preprint" = not peer reviewed.

**Last 1–3 weeks (since ~22 Nov 2026):** little genuinely new. (a) Press coverage on 9–10 Dec 2026 (The 74 via Stacker) of the Eedi/Google DeepMind expanded RCT, whose report is dated 29 Oct 2026. (b) arXiv 2612.14193 (9 Dec 2026), which uses simulated learners only. (c) v2 of arXiv 2610.12125 (9 Dec 2026). (d) The Wu et al. meta-analysis in the December 2026 HSSC issue. I found no new human-learner RCT first released in the last week.

## 1. Already in repo notes

Bastani et al. PNAS 2025 · Kestin et al. Sci Rep 2025 · Tutor CoPilot (Wang et al.) · De Simone/World Bank Nigeria (still a working paper, PRWP 11125; no journal version found) · LearnLM/Eedi exploratory RCT (arXiv 2512.23633) · Contractor & Reyes (IZA DP 18792; a v2 is now on arXiv 2607.08849, 4 Oct 2026) · Shen & Tamkin skill formation · MRBench · MathTutorBench · StudentSim · ETQ-AI · &Tutor/Persimmon/TutorMoments · Oreopoulos et al. NUMI mastery (NBER w35621) · Oreopoulos & Low Khanmigo (w35620) · SCALE map · Kosmyna "Your Brain on ChatGPT" · Shaw & Nave "cognitive surrender" · OECD 2026 · Fisher et al. explanation-search overconfidence · Deslauriers et al. · retrieval/spacing/worked-example classics · Pardos & Bhandari 2024 · LLM-as-judge physics grading · "Making AI-generated feedback matter".

## 2. New findings

### Human-learner trials

**1. Li, Bray, Martin, … H. Bastani, … Zhu. "Instructor-designed AI improves learning in a randomized trial across 19 universities."** arXiv 2611.19099, 14 Nov 2026. Preprint. https://arxiv.org/abs/2611.19099

- Design: a preregistered cluster RCT. 55 classes were randomized, with control classes deferred by one term. About 7,200 students in mostly applied-STEM courses took part from spring 2025 to spring 2026.
- Tools: instructors built their own AI tools, including Socratic coaches in 19 classes, practice and exam-prep tutors in 18, and course navigators in 25.
- Results: on proctored, in-person, AI-proof exams, the effect was +0.32 SD at the student level (95% CI 0.06–0.59) and +0.26 SD at the class level. Engagement and satisfaction did not change.
- Limits: the trial cannot separate the effects of different tools. The consent rate averaged 79%.
- **Implication:** course-specific grounding and exam-aligned practice are the plausible active ingredients. This supports the "your materials, your exam" positioning. Satisfaction and engagement are not usable proxies for learning, so evaluate on closed-book, exam-format items.

**2. LearnLM Team, Google & Eedi. "Measuring the impact of AI tutoring, from near transfer to standardised tests: An expanded RCT in UK mathematics classrooms."** Report dated 29 Oct 2026, covered by the press on 9–10 Dec. Company technical report, preregistered as AEARCTR-0018079. https://services.google.com/fh/files/misc/learnlm_oct26.pdf

- Design: N = 1,179 students in Years 8–10 at 10 schools over 10 weeks. Four arms followed a wrong answer: standard remediation, expert human tutor, supervised Gemini, and supervised Gemini plus a personalized learner-history summary.
- Near-term results: tutoring beat remediation on immediate correction and near transfer. On the mid-trial quiz, AI with personalized context scored 63.5% against 59.6% for remediation. On questions returning after more than 7 days, all tutored arms scored about 59–60%, against 47.6% for remediation.
- Standardized test: there was **no gain on Star Maths**. AI with question context scored −0.01 SD [−0.15, +0.14], AI with personalized context +0.02 SD, and expert human tutors −0.09 SD.
- The authors' explanation: deeper remediation **reduced curriculum coverage**. Each +1 SD in units completed corresponded to +0.09 SD on Star Maths.
- Personalized context produced no measurable benefit. The AI asked a follow-up check in 91% of conversations, against 60% for human tutors.
- **Implication:** an exam-prep tutor must manage a depth-versus-breadth budget against the exam date and syllabus coverage. Pasting learner history into the prompt is not personalization. Treat a learner model as useful only when it changes the next task.

**3. Yang, Van Alstyne, Dellarocas. "When AI Tutors Speak: Evidence from a Randomized Field Experiment."** arXiv 2609.23958, 21 Sep 2026. Preprint, preregistered. https://arxiv.org/abs/2609.23958

- Design: 86 online-MBA corporate-finance students were randomized to a structured tutor grounded in course materials or to a holdout that kept free consumer AI.
- Results: tutored students gained +6.63 points (p = .007). Answers reaching relational quality rose from 8% to 49%, against 8% to 27% in the holdout. The final exam moved +2.6/100 in the same direction.
- Voice versus text, varied within students, made no learning difference. Voice cost 2.8× as much and students preferred it.
- **Implication:** the right comparator for a standalone tutor is "student plus ChatGPT", not "no AI". Pedagogical structure beats a humanlike modality, so deprioritize voice for learning claims.

**4. Chung, Zhang, Kung, H. Bastani, O. Bastani. "Effective Personalized AI Tutors via LLM-Guided Reinforcement Learning."** arXiv 2608.16907 (page shows v1 dated 10 Jul 2026). Preprint. https://arxiv.org/abs/2608.16907

- Design: 1,047 students at 10 Taipei high schools in a 5-month Python course were individually randomized, and 770 were analyzed. Both arms used the same guarded chatbot. Treatment added RL-based problem sequencing that used LLM-judged chat quality (answer-seeking versus explanation-seeking), estimated serious attempts and code-edit traces.
- Result: unassisted final exam +0.15 SD (SE 0.07). Mediation analysis points to engagement.
- **Implication:** the learner model has shown causal value in **choosing the next problem**, not in rewriting chat replies. Log behavioural signals (attempt seriousness, answer-seeking) and feed them to the sequencer.

**5. Harrison, Khowaja, Dobson, Uwimpuhwe, Higgins. "Evaluating AI Tutoring at the Speed of Innovation: Practitioner-Led Micro-Randomised Trials … in GCSE Science."** arXiv 2609.14789, 13 Sep 2026. Preprint. https://arxiv.org/abs/2609.14789

- Design: a 4-week trial of an AI revision platform (Medly) against business-as-usual self-directed revision. 929 students took the baseline and 644 completed post-testing, so attrition was 30.7%.
- Result: Hedges' g = 0.33 [0.18, 0.48] on curriculum-aligned, non-standardized tests.
- **Implication:** AI-supported exam revision can beat self-directed revision. The study's fast, small micro-RCT model fits an open-source project's evaluation budget.

**6. Asher, Cao, Carvalho. "Turning Errors into Successes: Designing LLM Tutoring Around Scaffolded Error Correction."** arXiv 2611.20061, 15 Nov 2026. Preprint, preregistered. https://arxiv.org/abs/2611.20061

- Design: 400 adults practiced setting up constraint equations.
- Results: Socratic error-resolution dialogue gave +0.24 SD on a practice-aligned posttest compared with explanations. It took about twice as long. Personalized LLM explanations were no better than generic ones, and neither beat simply showing the correct answer. There was no delayed test.
- **Implication:** after an error, have the learner repair it in dialogue. Do not spend effort on polished personalized explanations as such.

**7. Maier, Schwabe, Schneider, Feuerriegel. "Designing Against Deskilling: Metacognitive Feedback Reduces Cognitive Offloading to LLM Assistants."** arXiv 2609.20143, 17 Sep 2026. Preprint, preregistered. https://arxiv.org/abs/2609.20143

- Design: N = 704 online participants in a 2×2 design plus a no-AI control, practicing fractions with an assistant that gave answers on request.
- Results: metacognitive feedback about the consequences of offloading cut answer offloading (OR 0.47) and improved the unaided test (OR 1.51). An effort-based reward did nothing.
- **Implication:** show learners their own offloading pattern next to their unaided accuracy. Do not gamify abstinence.

**8. Rismanchian, Uzun, Matayoshi, Cosyn, Kurd-Misto. "Faster Completion, Less Learning…"** arXiv 2605.21629, v3 13 Jul 2026. Preprint; quasi-experimental ALEKS panel data. https://arxiv.org/abs/2605.21629

- Time on task: after ChatGPT's release, college time on AI-susceptible word problems fell 26.9% over 11 quarters. The divergence vanished under proctoring.
- Proctored retention items showed a 25% drop in the odds of a correct answer, while unproctored items moved in the opposite direction.
- **Implication:** in-app correctness on unproctored practice is inflated. Mastery claims need closed-book attempts, and a sudden drop in time on task is a warning signal.

### Mechanism and observational evidence

**9. Ahtisham, Vanacore, …, Kizilcec. "Examining Variation in How Guided AI Tutors Resolve Student Impasses."** arXiv 2609.38346, 29 Sep 2026. Preprint. https://arxiv.org/abs/2609.38346

- Data: 1,260 real chemistry-tutor sessions.
- Results: each extra impasse turn lowered the odds of recovery (AOR 0.873). Repeated scripted Socratic questions became less useful as the impasse deepened, while directly addressing the error became more useful (AOR 1.14). Recovery was 39.8% when the tutor addressed the error and 28.1% after a repeated scripted question.
- **Implication:** set an escalation rule. After about 2 failed guiding turns, address the specific error or show one worked step.

**10. Kobler, Clemson, Sun, Kummerfeld. "Your Students Don't Use LLMs Like You Wish They Did."** ACL 2026; arXiv 2604.23486. https://arxiv.org/abs/2604.23486

- Data: 12,650 messages in 4 courses.
- Findings: students mostly extract answers, and use spikes near deadlines. Deployment context predicts usage more than system design does.
- **Implication:** design for the cramming window. Apply guardrails turn by turn, since evaluating whole dialogues misses answer extraction.

**11. Eleftheriou, Pallis, Constantinides. "Confidence Without Competence in AI-Assisted Knowledge Work."** arXiv 2604.09444, Apr 2026. Preprint. https://arxiv.org/abs/2604.09444

- Design: N = 85 participants.
- Results: a standard LLM gave the highest perceived understanding and the lowest objective learning. Guided hints gave the largest gains.
- **Implication:** never use self-rated understanding as mastery. Show learners their predicted versus actual scores.

**12. Fan, Tang, …, Gašević. "Beware of Metacognitive Laziness."** BJET 56(2), 2025; arXiv 2412.09315. Peer-reviewed. https://arxiv.org/abs/2412.09315

- Design: 117 university students randomized to ChatGPT, a human expert, writing analytics or no support.
- Results: ChatGPT improved essay scores but did not improve knowledge gain or transfer.
- **Implication:** product quality and learning are separate outcomes.

### Evaluating tutors, benchmarks and learner models

**13. Domínguez Figaredo & Fernández De la Cruz. "The learner who does not learn: when optimizing a pedagogical metric degrades LLM tutoring."** arXiv 2610.12125, v2 9 Dec 2026. Preprint. https://arxiv.org/abs/2610.12125

- Result: fine-tuning raised the automated pedagogy metric, while blind ratings by 31 educators fell from 4.46 to 3.03.
- **Implication:** never optimize prompts or models against one LLM-judged score.

**14. Fan, Deng, et al. "Rethinking LLM-Judged Helpfulness as a Pedagogy Signal."** arXiv 2607.28128, Jul 2026. Preprint, preregistered. https://arxiv.org/abs/2607.28128

- Findings: helpfulness ratings could not separate answer-giving from pedagogical policies. Answer-revealing turns were followed by less independent student work.
- **Implication:** pair a pedagogy rubric with deterministic leakage detectors in CI.

**15. Li, Macina, Geiping, Sachan. "Optimizing Tutor LLMs for Pedagogy While Maintaining Student Engagement."** arXiv 2612.14193, 9 Dec 2026. Preprint, simulated learners only. https://arxiv.org/abs/2612.14193

- Method: simulated students that can quit, plus an engagement reward. The authors report less solution leakage. No human learners were tested.
- **Implication:** include a disengaging or quitting learner in simulator tests.

**16. Srinivasa et al. (Scale AI). "TutorBench."** arXiv 2510.02663, Oct 2025. https://arxiv.org/abs/2510.02663

- Data: 1,490 expert-written samples.
- Result: no frontier model scored above 56%, and all models passed fewer than 60% of the diagnose/guide criteria.

**17. Adak et al. "Do LLM Tutors Actually Teach?"** arXiv 2610.15692, Oct 2026. Survey. https://arxiv.org/abs/2610.15692

- Finding: evidence is thinnest for tutoring that is conditioned on the learner and for delayed retention or transfer.

**18. He et al. "CoLearn."** arXiv 2609.21154 (EMNLP 2026). https://arxiv.org/abs/2609.21154

- Method: BKT with the LLM as the observation function.
- Evidence: only preference ratings (68–69%) and persona simulations, with no learning outcome.

**19. AlRabah et al. "InstructKG."** arXiv 2602.17111, v2 Nov 2026. https://arxiv.org/abs/2602.17111

- Method: builds prerequisite and part-of graphs from lecture materials. I verified no quantitative results.
- **Implication:** keep an explicit, inspectable prerequisite graph and mastery state outside the LLM. Graph edges extracted by an LLM need validation, because reversed prerequisites are a known failure.

### Generated questions and feedback

**20. An & Wang. "Student Use of LLMs and the Limits of AI-Generated Question Difficulty in Data Science Courses."** arXiv 2609.27063, Sep 2026. https://arxiv.org/abs/2609.27063

- Data: 7,888 responses to 311 LLM-written retrieval MCQs.
- Results: the LLM's difficulty labels and Bloom levels did not predict empirical difficulty (ρ = 0.06 and 0.02).
- **Implication:** calibrate difficulty from learner responses, using IRT-style item statistics, not LLM labels.

**21. Zhao, Jiao, Xu. "Beyond Score Accuracy: … Diagnostic Quality of LLM-Generated Structured Assessment."** arXiv 2610.09460, Oct 2026. https://arxiv.org/abs/2610.09460

- Data: 3,041 CS answers.
- Results: LLM feedback flagged misconceptions in 5–7% of cases, against 15–31% for teachers. Its tone was uniformly positive and its rubric sub-scores were redundant (r = 0.82–0.99).
- **Implication:** require an explicit misconception diagnosis and severity-calibrated feedback in the grading schema. Audit those fields, not just score agreement.

**22. An et al. "LLM-Generated Retrieval Practice Questions."** arXiv 2507.05629, 2025.

- Design: about 60 students, not randomized.
- Result: 89% versus 73%.
- This is weak evidence. I found no randomized delayed-test study of LLM-generated retrieval questions.

### Vendor studies and meta-analyses

**23. OpenAI, "Understanding AI and learning outcomes."** 4 Mar 2026. Vendor-reported. https://openai.com/index/understanding-ai-and-learning-outcomes/

- Study Mode RCT: over 300 college students. Microeconomics scores were about 15% higher than a no-AI control, while neuroscience showed no distinguishable difference. OpenAI calls the results early.
- **Google, "AI in Education Report" (Nov 2026):**
  - It cites a Japanese undergraduate Guided Learning RCT: a 4.5-hour session gave +0.14 SD against internet plus PDFs.
  - It cites a Sierra Leone result of 0.26 SD.
  - It reports that optional "tutor-on-the-side" deployments at Coursera and ASU produced no gains because adoption was low (30% and 39.3%).
  - The underlying reports were not found publicly. https://services.google.com/fh/files/misc/ai_in_education_report_nov26.pdf
- **Anthropic:** I found no outcome study of Claude's learning mode.

**24. Meta-analyses.**

- **Wang & Fan (HSSC 2025, g = 0.867) was retracted on 22 Apr 2026** over discrepancies in the meta-analysis, so do not cite it. Wu et al. (HSSC 13, Dec 2026; 35 studies from 2022–2024, N = 4,193) report g = 0.670. Most included studies are short and measure immediate outcomes. https://ideas.repec.org/a/pal/palcom/v13y2026i1d10.1057_s41599-026-07019-z.html
- Wei, _Front. Psychol._ 17:2029407 (11 Nov 2026), a mini-review: none of the 12 studies measured assisted, immediate unaided and delayed unaided performance with verified AI exclusion. In Barcaui 2025, ChatGPT users scored lower at day 45 (d = 0.68, 85 completers). https://pmc.ncbi.nlm.nih.gov/articles/PMC13797729/

## 3. Synthesis: design principles for durable learning rather than offloading

1. **Ground the tutor in the learner's own course and exam format.** Generic consumer AI is the comparator to beat. Structured, course-grounded tutors beat consumer-AI access (#1, #3), while optional add-on tutors go unused (#23).
2. **Measure mastery only on closed-book, unaided attempts.** Keep assisted practice as a separate score. Unproctored correctness is inflated (#8), and perceived understanding is anti-correlated with actual learning under plain LLMs (#11, #12).
3. **Withhold answers until the learner has attempted, then escalate quickly.** Socratic error repair helps (#6), but after about 2 failed guiding turns, address the specific error or give one worked step (#9). This avoids a rigid "never tell" rule.
4. **End each resolved error with a fresh check, and revisit it after more than 7 days.** Follow-up checks were the AI's distinctive behaviour in the Eedi trial (91% vs 60%), and tutored learners kept a +11–12 point advantage on items returning after a week (#2).
5. **Budget depth against syllabus coverage before the exam date.** Deep remediation without coverage control erased gains on the broad test (#2). The planner should track topic coverage of past exams and allocate time accordingly.
6. **Put adaptivity into task selection, driven by an explicit learner model.** Causal gains came from adaptive sequencing (#4). Appending learner history to the prompt did nothing (#2), and LLM-only personalization of explanations did nothing (#6). Keep a BKT-style or IRT-style state and prerequisite graph outside the LLM, and verify that it changes decisions (#17–19).
7. **Show learners their offloading and calibration.** Metacognitive feedback reduced offloading and improved unaided scores, while rewards did not (#7). Display predicted versus actual results and how often a learner requested a solution.
8. **Calibrate generated items empirically, and treat past exams as the anchor.** LLM difficulty and Bloom labels are noise (#20). Item difficulty should come from response data, and question style should be matched to the uploaded past exams.
9. **Make grading diagnose the error instead of praising.** LLM feedback misses most misconceptions and stays positive (#21). The assessment schema should require a named misconception, its severity and one next action. Audit false passes separately.
10. **Never tune against a single LLM-judged pedagogy score.** Use deterministic leakage and independence detectors, rubric judges, quitting-learner simulations and periodic human review (#13–16).
11. **Design for deadline cramming.** Usage concentrates before deadlines and turns into answer extraction (#10). Exam mode should default to interleaved retrieval and practice exams, with turn-level answer gating.
12. **Prefer structure over polish.** Voice and humanlike features raised cost and preference but not learning (#3). Engagement matters only when it is productive (#4, #15).

## 4. Open questions and weak evidence

- **Durability:** almost no study has a delayed (more than 1 month), unaided, AI-excluded outcome (#24). The 19-university trial (#1) used end-of-course exams; persistence beyond them is unknown.
- **Population fit:** the strongest learner-modeling evidence is from high-school or K–12 settings (#2, #4). Self-directed university learners who upload their own materials, with no instructor in the loop, are essentially untested, and every positive trial had instructor or teacher design.
- **Supervision:** the Eedi results involve human review of every message. Autonomous equivalence is unproven, and an unsupervised 15k-student trial is still in progress.
- **Narrow versus broad measures:** proximate gains did not transfer to standardized tests within 10 weeks (#2). Whether they accumulate over a semester is open.
- **Vendor evidence:** Study Mode, Guided Learning and the Medly results are vendor-run or vendor-reported, mostly not peer reviewed, and several of the underlying reports are not public.
- **Meta-analyses:** these pool short, immediate, heterogeneous studies, and one prominent example was retracted. Treat pooled g values of 0.6–0.7 as an upper bound, not a forecast.
- **Generated questions and grading:** there is no randomized delayed-test evidence for LLM-generated retrieval questions. Misconception-detection rates for LLM graders are low, and the human baseline is itself noisy.
- **Socratic versus direct:** effects are small (+0.24 SD), come from immediate tests, and depend on context. A SIGCSE 2026 poster (178 CS1 students) found that Socratic hints increased time and repeat errors; I verified the abstract only.
- **Prerequisite extraction:** extracting prerequisite graphs from arbitrary uploads has no verified accuracy numbers in what I read.
- **Simulated-learner training:** tutors trained against simulated learners (#15, &Tutor) still have no human learning outcomes.
