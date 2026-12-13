import { useI18n } from "./i18n";
const notes = {
  resume: [
    "Continue where you left off / Resume the attempt you started {started}.",
    "Weitermachen / Setze den {started} begonnenen Versuch fort.",
  ],
  resume_hidden: [
    "Continue a problem / Resume the attempt you started {started}.",
    "Aufgabe fortsetzen / Setze den {started} begonnenen Versuch fort.",
  ],
  learn: [
    "New · {title} / Study the worked example first, then try one yourself.",
    "Neu · {title} / Erst das Lösungsbeispiel lesen, dann selbst versuchen.",
  ],
  learn_lesson: [
    "New · {title} / Read the lesson page first, then try one yourself.",
    "Neu · {title} / Erst die Lektion lesen, dann selbst versuchen.",
  ],
  lesson: [
    "Lesson · {title} / No practice problem yet · read the lesson page.",
    "Lektion · {title} / Noch keine Übungsaufgabe · lies die Lektion.",
  ],
  probe: [
    "Check · {title} / Two misses in a row · check this prerequisite first.",
    "Check · {title} / Zweimal daneben · prüfe zuerst diese Voraussetzung.",
  ],
  placement: [
    "Quick check {step} / Try it without help. Each answer shows the plan where to start.",
    "Kurzer Check {step} / Ohne Hilfe versuchen. Jede Antwort zeigt dem Plan, wo er ansetzt.",
  ],
  review: [
    "Mixed problem {n} / Spaced review that is due today.",
    "Gemischte Aufgabe {n} / Wiederholung mit Abstand, heute fällig.",
  ],
  review_mastery: [
    "Mixed problem {n} / Later-day check {step} of 2 · recall it after a night's sleep.",
    "Gemischte Aufgabe {n} / Prüfung {step} von 2 an einem späteren Tag · nach einer Nacht abrufen.",
  ],
  review_maintenance: [
    "Mixed problem {n} / Keeps a mastered topic fresh.",
    "Gemischte Aufgabe {n} / Hält ein gemeistertes Thema frisch.",
  ],
  reentry: [
    "Warm-up {n} / Welcome back · a short recall before the plan picks up.",
    "Aufwärmen {n} / Willkommen zurück · kurz abrufen, dann geht der Plan weiter.",
  ],
  mixed: [
    "Mixed problem {n} / Exam-style mixed practice.",
    "Gemischte Aufgabe {n} / Gemischte Übung im Prüfungsformat.",
  ],
  error_review: [
    "Mistake review / Revisit earlier mistakes before the exam.",
    "Fehlerrückblick / Frühere Fehler vor der Prüfung noch einmal angehen.",
  ],
  mock: [
    "Mock exam / Timed mock exam of about {minutes} minutes.",
    "Probeklausur / Probeklausur auf Zeit, etwa {minutes} Minuten.",
  ],
  sealed_mock: [
    "Sealed past paper / Your reserved past paper under exam conditions.",
    "Versiegelte Altklausur / Deine reservierte Altklausur unter Prüfungsbedingungen.",
  ],
  resume_mock: [
    "Resume your mock exam / Your mock exam is still open.",
    "Probeklausur fortsetzen / Deine Probeklausur ist noch offen.",
  ],
  resume_sealed: [
    "Resume the sealed paper / Your sealed paper is still open.",
    "Versiegelte Klausur fortsetzen / Deine versiegelte Klausur ist offen.",
  ],
  resume_worksheet: [
    "Resume your worksheet / Finish and grade your printed worksheet.",
    "Arbeitsblatt fortsetzen / Schließe dein gedrucktes Arbeitsblatt ab und bewerte es.",
  ],
  exam_today: [
    "Exam is today · no new work planned.",
    "Heute ist die Prüfung · nichts Neues geplant.",
  ],
  exam_passed: [
    "The exam date has passed · nothing planned.",
    "Der Prüfungstermin ist vorbei · nichts geplant.",
  ],
  spent_today: [
    "About {spent} min done today. {left} of {minutes} min left.",
    "Heute schon etwa {spent} Min. gelernt. {left} von {minutes} Min. übrig.",
  ],
  open_attempt_over_budget: [
    "An open attempt needs {minutes} more minutes · finish it when you have time.",
    "Ein offener Versuch braucht noch {minutes} Min. · schließe ihn ab, wenn du Zeit hast.",
  ],
  open_attempt_unresumable: [
    "An open attempt cannot be resumed · its problem was revised or withdrawn.",
    "Ein offener Versuch kann nicht fortgesetzt werden · die Aufgabe wurde geändert oder zurückgezogen.",
  ],
  sealed_flagged_left_out: [
    "{count} flagged problem(s) are left out of the sealed paper.",
    "{count} gemeldete Aufgabe(n) fehlen in der versiegelten Klausur.",
  ],
  sealed_reserved: [
    "The sealed paper ({minutes} min) is reserved for {start} to {end}.",
    "Die versiegelte Klausur ({minutes} Min.) ist für {start} bis {end} reserviert.",
  ],
  sealed_window_passed: [
    "The sealed-paper window ({start} to {end}) has passed. The paper stays sealed.",
    "Das Zeitfenster der versiegelten Klausur ({start} bis {end}) ist vorbei. Sie bleibt versiegelt.",
  ],
  sealed_needs_time: [
    "The sealed paper needs {minutes} min under exam conditions before {before}.",
    "Die versiegelte Klausur braucht {minutes} Min. unter Prüfungsbedingungen vor dem {before}.",
  ],
  probe_unavailable: [
    "No problem is available to check the prerequisites of {title}. Its review goes ahead.",
    "Für die Voraussetzungen von {title} gibt es keine Prüfaufgabe. Die Wiederholung findet statt.",
  ],
  review_waits_open_probe: [
    "The review of {title} waits for the open prerequisite check · finish that first.",
    "Die Wiederholung von {title} wartet auf die offene Voraussetzungsprüfung · schließe sie zuerst ab.",
  ],
  review_waits_probe_today: [
    "The review of {title} waits for today's check on {prerequisite}.",
    "Die Wiederholung von {title} wartet auf die heutige Prüfung zu {prerequisite}.",
  ],
  review_waits_probe: [
    "The review of {title} waits for a check on {prerequisite} (one check at a time).",
    "Die Wiederholung von {title} wartet auf eine Prüfung zu {prerequisite} (eine nach der anderen).",
  ],
  probe_did_not_fit: [
    "The check on {title} did not fit today. Reviews of {waiting} wait for it.",
    "Die Prüfung zu {title} passte heute nicht. Die Wiederholungen von {waiting} warten darauf.",
  ],
  probe_is_rehearsal: [
    "Today's prerequisite check also serves as a same-day rehearsal.",
    "Die heutige Voraussetzungsprüfung dient zugleich als Wiederholung am selben Tag.",
  ],
  check_waits_for_sleep: [
    "The check on {titles} counts from {at} (one sleep after the last step).",
    "Die Prüfung zu {titles} zählt ab {at} (eine Nacht nach dem letzten Schritt).",
  ],
  pass_first: [
    "Pass first: the {core} topics that carry {share}% of the points are {secured}% secured. {waiting} other new topic(s) wait under Keep going.",
    "Erst bestehen: Die {core} Themen mit {share} % der Punkte sind zu {secured} % gesichert. {waiting} weitere neue Themen warten unter „Weitermachen“.",
  ],
  last_study_day: [
    "Reviews come first on the last study day.",
    "Am letzten Lerntag kommen Wiederholungen zuerst.",
  ],
  triage: [
    "Today’s plan covers {minutes} min. More practice is available afterwards.",
    "Heute sind {minutes} Min. vorgesehen. Danach kannst du weiterüben.",
  ],
  topics_at_risk: [
    "At your current pace, {count} topic(s) will not be reached before the exam · {titles}.",
    "In deinem bisherigen Tempo werden {count} Thema/Themen vor der Prüfung nicht erreicht · {titles}.",
  ],
  over_budget: ["Did not fit into today's time.", "Hat heute nicht mehr in die Zeit gepasst."],
  already_planned: [
    "Its problem is already planned today.",
    "Die Aufgabe ist heute schon eingeplant.",
  ],
  new_capped: [
    "Last study day · new material is capped at {minutes} min.",
    "Letzter Lerntag · Neues ist auf {minutes} Min. begrenzt.",
  ],
  waiting_prerequisites: ["Waiting for its prerequisites.", "Wartet auf seine Voraussetzungen."],
  not_reached_today: ["Not reached today.", "Heute nicht erreicht."],
  no_problem: [
    "No practice problem yet · needs another problem.",
    "Noch keine Übungsaufgabe · braucht eine weitere Aufgabe.",
  ],
  single_problem_family: [
    "Only one problem in this family · a later check needs another.",
    "Nur eine Aufgabe in dieser Familie · eine spätere Prüfung braucht eine weitere.",
  ],
  no_prerequisite_problem: [
    "No problem to check {prerequisite} after misses on {title}.",
    "Keine Aufgabe, um {prerequisite} nach Fehlern bei {title} zu prüfen.",
  ],
  no_fresh_rehearsal: [
    "No fresh problem left for a same-day rehearsal.",
    "Keine neue Aufgabe mehr für eine Wiederholung am selben Tag.",
  ],
  no_usable_review: [
    "No usable problem left for this review.",
    "Keine nutzbare Aufgabe mehr für diese Wiederholung.",
  ],
  no_fresh_in_family: [
    "No fresh problem left in this family.",
    "Keine neue Aufgabe mehr in dieser Familie.",
  ],
  waiting_for_sleep: [
    "Your next check counts after a night’s sleep. It opens at {until}.",
    "Die nächste Prüfung zählt nach einer Nacht. Sie öffnet um {until}.",
  ],
  next_check: ["Your next check is on {on}.", "Deine nächste Prüfung ist am {on}."],
  needs_problems: [
    "The next check needs a fresh question.",
    "Für die nächste Prüfung fehlt eine neue Aufgabe.",
  ],
  all_done: ["No more questions are due.", "Es sind keine weiteren Aufgaben fällig."],
  paused: [
    "This course is paused at 0 minutes a day.",
    "Dieser Kurs ist mit 0 Minuten pro Tag pausiert.",
  ],
  course_paused: [
    "Paused: this course is set to 0 minutes a day. Open attempts stay available.",
    "Pausiert: für diesen Kurs sind 0 Min. pro Tag eingestellt. Offene Versuche bleiben verfügbar.",
  ],
} as const;
// Optional review details the server adds to entry params.
const extras = {
  pulled_forward: ["ready early", "früher bereit"],
  overdue_day: ["first planned yesterday", "eigentlich gestern geplant"],
  overdue_days: ["first planned {n} days ago", "eigentlich vor {n} Tagen geplant"],
} as const;
export type PlanNote = {
  code: keyof typeof notes;
  params: Record<string, string | string[] | number | boolean>;
};
export function usePlanText() {
  const { locale } = useI18n();
  return ({ code, params }: PlanNote) => {
    const template = notes[code]?.[locale === "de" ? 1 : 0];
    if (!template) return [locale === "de" ? "Plantext nicht verfügbar" : "Plan text unavailable"];
    const lang = locale === "de" ? 1 : 0;
    const suffix = [
      String(params.pulled_forward) === "true" ? extras.pulled_forward[lang] : "",
      Number(params.overdue_days) === 1
        ? extras.overdue_day[lang]
        : Number(params.overdue_days) > 1
          ? extras.overdue_days[lang].replace("{n}", String(params.overdue_days))
          : "",
    ].filter(Boolean);
    const parts = template.split(" / ");
    if (suffix.length) parts[parts.length - 1] += " · " + suffix.join(" · ");
    return parts.map((part) =>
      part.replace(/\{(\w+)\}/g, (_, key: string) => {
        const value = params[key];
        if (Array.isArray(value)) return value.join(", ");
        if (typeof value === "string" && /^\d{4}-\d{2}-\d{2}/.test(value)) {
          const date = new Date(value.length === 10 ? value + "T12:00:00" : value);
          if (key === "started") {
            const today = date.toDateString() === new Date().toDateString();
            const day = date.toLocaleDateString(locale, { dateStyle: "medium" });
            return today ? ["today", "heute"][lang] : ["on ", "am "][lang] + day;
          }
          return date.toLocaleString(
            locale,
            key === "until"
              ? { timeStyle: "short" }
              : { dateStyle: "medium", timeStyle: key === "at" ? "short" : undefined },
          );
        }
        return String(value);
      }),
    );
  };
}
