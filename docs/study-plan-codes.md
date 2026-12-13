# Study plan text codes

`GET /study/today` and `POST /study/today/more` return learner-facing text as
`{code, params}` (`PlanNote`). The client renders it in English or German. The
copy below is the reference wording. Parameters are strings, numbers or string
lists. Titles are concept titles, and dates are ISO dates or datetimes. A test
(`test_every_plan_text_code_is_documented`) checks that every code the planner
emits is listed here.

## Entry text (`EntryView.text`)

Label and short reason of a plan entry. Hidden-method entries (reviews,
re-entry, mixed) are numbered with `n` and never name the method or topic.

| Code                 | Params                                         | English label / reason                                                                       | German label / reason                                                                            |
| -------------------- | ---------------------------------------------- | -------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------ |
| `resume`             | `started`                                      | Continue where you left off / Resume the attempt you started on {started}.                   | Weitermachen / Setze den am {started} begonnenen Versuch fort.                                   |
| `resume_hidden`      | `started`                                      | Continue a problem / Resume the attempt you started on {started}.                            | Aufgabe fortsetzen / Setze den am {started} begonnenen Versuch fort.                             |
| `learn`              | `title`                                        | New: {title} / Study the worked example first, then try one yourself.                        | Neu: {title} / Erst das Lösungsbeispiel lesen, dann selbst versuchen.                            |
| `learn_lesson`       | `title`                                        | New: {title} / Read the lesson page first, then try one yourself.                            | Neu: {title} / Erst die Lektion lesen, dann selbst versuchen.                                    |
| `lesson`             | `title`                                        | Lesson: {title} / No practice problem yet: read the lesson page.                             | Lektion: {title} / Noch keine Übungsaufgabe: lies die Lektion.                                   |
| `probe`              | `title`                                        | Check: {title} / Two misses in a row: check this prerequisite first.                         | Check: {title} / Zweimal daneben: prüfe zuerst diese Voraussetzung.                              |
| `placement`          | `title`, `step`, `of`                          | Quick check {step} of {of} / Try it without help. Each answer shows the plan where to start. | Kurzer Check {step} von {of} / Ohne Hilfe versuchen. Jede Antwort zeigt dem Plan, wo er ansetzt. |
| `review`             | `n`, `overdue_days`, `pulled_forward?`         | Mixed problem {n} / Spaced review that is due today.                                         | Gemischte Aufgabe {n} / Wiederholung mit Abstand, heute fällig.                                  |
| `review_mastery`     | `n`, `step`, `overdue_days`, `pulled_forward?` | Mixed problem {n} / Later-day check {step} of 2: recall it after a night's sleep.            | Gemischte Aufgabe {n} / Prüfung {step} von 2 an einem späteren Tag: nach einer Nacht abrufen.    |
| `review_maintenance` | `n`, `overdue_days`, `pulled_forward?`         | Mixed problem {n} / Keeps a mastered topic fresh.                                            | Gemischte Aufgabe {n} / Hält ein gemeistertes Thema frisch.                                      |
| `reentry`            | `n`                                            | Warm-up {n} / Welcome back: a short recall before the plan picks up.                         | Aufwärmen {n} / Willkommen zurück: kurz abrufen, dann geht der Plan weiter.                      |
| `mixed`              | `n`                                            | Mixed problem {n} / Exam-style mixed practice.                                               | Gemischte Aufgabe {n} / Gemischte Übung im Prüfungsformat.                                       |
| `error_review`       |                                                | Mistake review / Revisit earlier mistakes before the exam.                                   | Fehlerrückblick / Frühere Fehler vor der Prüfung noch einmal angehen.                            |
| `mock`               | `minutes`                                      | Mock exam / Timed mock exam of about {minutes} minutes.                                      | Probeklausur / Probeklausur auf Zeit, etwa {minutes} Minuten.                                    |
| `sealed_mock`        | `minutes`                                      | Sealed past paper / Your reserved past paper under exam conditions.                          | Versiegelte Altklausur / Deine reservierte Altklausur unter Prüfungsbedingungen.                 |
| `resume_mock`        |                                                | Resume your mock exam / Your mock exam is still open.                                        | Probeklausur fortsetzen / Deine Probeklausur ist noch offen.                                     |
| `resume_sealed`      |                                                | Resume the sealed paper / Your sealed paper is still open.                                   | Versiegelte Klausur fortsetzen / Deine versiegelte Klausur ist offen.                            |
| `resume_worksheet`   |                                                | Resume your worksheet / Finish and grade your printed worksheet.                             | Arbeitsblatt fortsetzen / Schließe dein gedrucktes Arbeitsblatt ab und bewerte es.               |

Placement labels never show `title`: naming the topic would cue the answer. `of` counts the
probes answered, open and still planned, so it can shrink when the check stops early.

`overdue_days > 0` may append "first planned {overdue_days} days ago" ("yesterday" for 1). With
`pulled_forward`, the check is due later but already counts: "Ready early".

## Course messages (`CourseToday.messages`)

| Code                       | Params                                                            | English                                                                                         | German                                                                                                         |
| -------------------------- | ----------------------------------------------------------------- | ----------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| `exam_today`               |                                                                   | Exam is today: no new work planned.                                                             | Heute ist die Prüfung: nichts Neues geplant.                                                                   |
| `exam_passed`              |                                                                   | The exam date has passed: nothing planned.                                                      | Der Prüfungstermin ist vorbei: nichts geplant.                                                                 |
| `course_paused`            |                                                                   | Paused: this course is set to 0 minutes a day. Open attempts stay available.                    | Pausiert: für diesen Kurs sind 0 Min. pro Tag eingestellt. Offene Versuche bleiben verfügbar.                  |
| `spent_today`              | `spent`, `left`, `minutes`                                        | About {spent} min done today; {left} of {minutes} min left.                                     | Heute schon etwa {spent} Min. gelernt; {left} von {minutes} Min. übrig.                                        |
| `open_attempt_over_budget` | `minutes`                                                         | An open attempt needs {minutes} more minutes: finish it when you have time.                     | Ein offener Versuch braucht noch {minutes} Min.: schließe ihn ab, wenn du Zeit hast.                           |
| `open_attempt_unresumable` |                                                                   | An open attempt cannot be resumed: its problem was revised or withdrawn.                        | Ein offener Versuch kann nicht fortgesetzt werden: die Aufgabe wurde geändert oder zurückgezogen.              |
| `sealed_flagged_left_out`  | `count`                                                           | {count} flagged problem(s) are left out of the sealed paper.                                    | {count} gemeldete Aufgabe(n) fehlen in der versiegelten Klausur.                                               |
| `sealed_reserved`          | `minutes`, `start`, `end`                                         | The sealed paper ({minutes} min) is reserved for {start} to {end}.                              | Die versiegelte Klausur ({minutes} Min.) ist für {start} bis {end} reserviert.                                 |
| `sealed_window_passed`     | `start`, `end`                                                    | The sealed-paper window ({start} to {end}) has passed; the paper stays sealed.                  | Das Zeitfenster der versiegelten Klausur ({start} bis {end}) ist vorbei; sie bleibt versiegelt.                |
| `sealed_needs_time`        | `minutes`, `before`                                               | The sealed paper needs {minutes} min under exam conditions; set the time aside before {before}. | Die versiegelte Klausur braucht {minutes} Min. unter Prüfungsbedingungen; plane die Zeit vor dem {before} ein. |
| `probe_unavailable`        | `title`                                                           | No problem is available to check the prerequisites of {title}; its review goes ahead.           | Für die Voraussetzungen von {title} gibt es keine Prüfaufgabe; die Wiederholung findet statt.                  |
| `review_waits_open_probe`  | `title`                                                           | The review of {title} waits for the open prerequisite check: finish that first.                 | Die Wiederholung von {title} wartet auf die offene Voraussetzungsprüfung: schließe sie zuerst ab.              |
| `review_waits_probe_today` | `title`, `prerequisite`                                           | The review of {title} waits for today's check on {prerequisite}.                                | Die Wiederholung von {title} wartet auf die heutige Prüfung zu {prerequisite}.                                 |
| `review_waits_probe`       | `title`, `prerequisite`                                           | The review of {title} waits for a check on {prerequisite} (one check at a time).                | Die Wiederholung von {title} wartet auf eine Prüfung zu {prerequisite} (eine nach der anderen).                |
| `probe_did_not_fit`        | `title`, `waiting[]`                                              | The check on {title} did not fit today; reviews of {waiting} wait for it.                       | Die Prüfung zu {title} passte heute nicht; die Wiederholungen von {waiting} warten darauf.                     |
| `probe_is_rehearsal`       |                                                                   | Today's prerequisite check also serves as a same-day rehearsal.                                 | Die heutige Voraussetzungsprüfung dient zugleich als Wiederholung am selben Tag.                               |
| `check_waits_for_sleep`    | `titles[]`, `at`                                                  | The check on {titles} counts from {at} (one sleep after the last step).                         | Die Prüfung zu {titles} zählt ab {at} (eine Nacht nach dem letzten Schritt).                                   |
| `last_study_day`           |                                                                   | Last study day: review first, keep new material light, sleep well.                              | Letzter Lerntag: zuerst wiederholen, wenig Neues, gut schlafen.                                                |
| `triage`                   | `minutes`, `reviews`, `review_minutes`, `others`, `other_minutes` | Today's {minutes} min do not fit everything; the rest is under Keep going.                      | Die heutigen {minutes} Min. reichen nicht für alles; der Rest liegt unter „Weitermachen“.                      |
| `topics_at_risk`           | `count`, `basis`, `titles[]`, `concept_ids[]`                     | At your current pace, {count} topic(s) will not be reached before the exam: {titles}.           | In deinem bisherigen Tempo werden {count} Thema/Themen vor der Prüfung nicht erreicht: {titles}.               |

`topics_at_risk.basis` is `observed_pace` (concepts secured per study day) or
`estimate` (before there is enough history).

## Reasons on lists

| Code                      | Where            | Params                  | English                                                       | German                                                                         |
| ------------------------- | ---------------- | ----------------------- | ------------------------------------------------------------- | ------------------------------------------------------------------------------ |
| `over_budget`             | displaced        |                         | Did not fit into today's time.                                | Hat heute nicht mehr in die Zeit gepasst.                                      |
| `already_planned`         | displaced        |                         | Its problem is already planned today.                         | Die Aufgabe ist heute schon eingeplant.                                        |
| `new_capped`              | displaced        | `minutes`               | Last study day: new material is capped at {minutes} min.      | Letzter Lerntag: Neues ist auf {minutes} Min. begrenzt.                        |
| `waiting_prerequisites`   | uncovered        | `concept_ids[]`         | Waiting for its prerequisites.                                | Wartet auf seine Voraussetzungen.                                              |
| `not_reached_today`       | uncovered        |                         | Not reached today.                                            | Heute nicht erreicht.                                                          |
| `no_problem`              | uncovered, needs |                         | No practice problem yet: needs another problem.               | Noch keine Übungsaufgabe: braucht eine weitere Aufgabe.                        |
| `single_problem_family`   | needs            |                         | Only one problem in this family: a later check needs another. | Nur eine Aufgabe in dieser Familie: eine spätere Prüfung braucht eine weitere. |
| `no_prerequisite_problem` | needs            | `prerequisite`, `title` | No problem to check {prerequisite} after misses on {title}.   | Keine Aufgabe, um {prerequisite} nach Fehlern bei {title} zu prüfen.           |
| `no_fresh_rehearsal`      | needs            |                         | No fresh problem left for a same-day rehearsal.               | Keine neue Aufgabe mehr für eine Wiederholung am selben Tag.                   |
| `no_usable_review`        | needs            |                         | No usable problem left for this review.                       | Keine nutzbare Aufgabe mehr für diese Wiederholung.                            |
| `no_fresh_in_family`      | needs            |                         | No fresh problem left in this family.                         | Keine neue Aufgabe mehr in dieser Familie.                                     |
