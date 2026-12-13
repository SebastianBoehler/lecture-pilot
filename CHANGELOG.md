# LecturePilot changelog

A product-level history of improvements for students and lecturers. Technical details remain in the commit history.

[View all GitHub Releases](https://github.com/SebastianBoehler/lecture-pilot/releases)

## [0.9.0](https://github.com/SebastianBoehler/lecture-pilot/releases/tag/v0.9.0) — Simpler generation and course sharing

Released 2026-10-12

Course creation now uses bounded generation steps, preserves saved work, and shows review findings for lecturer decisions. Course links make sharing easier.

### What changed

- **A clearer path to the exam** — Today shows the next task and keeps the start button in reach. Illustrations appear only when learning. Explore areas by exam weight, filter topics by mastery, follow the days until the exam and review proposed plan changes on a separate page.
- **Independent LecturePilot accounts** — Create an account with your verified university email and a separate LecturePilot password. ZDV credential login and automatic Alma/ILIAS synchronization have been removed. Existing accounts can retain their course access; new students use lecturer-issued join links. The PPI exam-protocol import has been removed.
- **Bounded generation with review notes** _(From feedback)_ — Learning goals, teaching tasks and lecture sections use fixed generation steps with targeted repairs. Remaining model review findings appear as warnings; structural checks still protect the draft.
- **Draft and publish lectures independently** _(From feedback)_ — Draft generation starts when a lecture’s learning goals are approved. Approved drafts can be published while other lectures are still being prepared. Interrupted generation shows a resume action.
- **Share courses with links and QR codes** — Share the course link, QR code or slide image. Enrollment remains required unless the lecturer explicitly enables a revocable join link.
- **Clear session expiry notices** _(From feedback)_ — An expired session prompts another sign-in and returns to the previous page.

### Deutsch

**Einfachere Generierung und Kursfreigabe**

Die Kurserstellung nutzt begrenzte Generierungsschritte, erhält gespeicherte Arbeit und zeigt Prüfhinweise für die Entscheidung der Lehrenden. Kurslinks erleichtern das Teilen.

- **Ein klarer Weg zur Prüfung** — Heute zeigt die nächste Aufgabe und hält den Startknopf in Reichweite. Schaubilder erscheinen nur beim Lernen. Filtere Themen nach Bereich und Lernstand, verfolge die Tage bis zur Prüfung und prüfe Planänderungen auf einer eigenen Seite.
- **Eigene LecturePilot-Konten** — Erstelle ein Konto mit bestätigter Uni-E-Mail und einem eigenen LecturePilot-Passwort. ZDV-Passwortanmeldung und automatische Alma/ILIAS-Synchronisierung wurden entfernt. Bestehende Konten können ihren Kurszugang behalten; neue Studierende nutzen Beitrittslinks der Lehrenden. Der PPI-Import von Prüfungsprotokollen wurde entfernt.
- **Begrenzte Generierung mit Prüfhinweisen** _(Aus Feedback)_ — Lernziele, Übungsaufgaben und Vorlesungsabschnitte entstehen in festen Schritten mit gezielten Reparaturen. Verbleibende Modellhinweise erscheinen als Warnungen; strukturelle Prüfungen schützen weiterhin den Entwurf.
- **Vorlesungen einzeln erstellen und veröffentlichen** _(Aus Feedback)_ — Die Entwurfserstellung startet nach der Freigabe der Lernziele einer Vorlesung. Freigegebene Entwürfe können veröffentlicht werden, während andere Vorlesungen noch entstehen. Unterbrochene Generierungen zeigen eine Aktion zum Fortsetzen.
- **Kurse mit Links und QR-Codes teilen** — Kurslink, QR-Code oder Folienbild teilen. Die Einschreibung bleibt erforderlich, sofern die Lehrperson nicht ausdrücklich einen widerrufbaren Beitrittslink aktiviert.
- **Klare Hinweise bei abgelaufenen Sitzungen** _(Aus Feedback)_ — Eine abgelaufene Sitzung zeigt einen Hinweis zur erneuten Anmeldung und führt zur vorherigen Seite zurück.

## [0.8.0](https://github.com/SebastianBoehler/lecture-pilot/releases/tag/v0.8.0) — Your feedback, better course creation

Released 2026-09-30

Feedback from lecturers helped improve learning-plan editing, generation recovery, and error guidance. This release also makes student practice and review planning easier to follow.

### What changed

- **Rename and remove learning goals** _(From feedback)_ — Edit goal titles and outcomes or remove goals directly in the learning plan. Changes require fresh approval before generation.
- **Repair failed lectures with clearer feedback** _(From feedback)_ — Checkpoint conflicts now identify the affected block and explain the correction. A new repair attempt keeps saved progress and receives a fresh bounded retry budget.
- **Catch learning-plan conflicts before authoring** _(From feedback)_ — Source-backed review checks whether proposed goals match the objective. Conflicts in approved plans direct lecturers back to plan review before teaching is generated.
- **Resume generation without losing completed lectures** _(From feedback)_ — Saved teaching work can continue after bounded request exhaustion. Completed drafts and professor approval requirements remain preserved.
- **Clearer practice and review planning** — Staged choice and reasoning attempts keep practice progress intact. Review plans bring upcoming work across courses together and offer private calendar exports.

### Deutsch

**Euer Feedback, bessere Kurserstellung**

Feedback von Lehrenden hat die Bearbeitung von Lernplänen, die Wiederaufnahme der Generierung und die Fehlerhinweise verbessert. Auch Übungen und die Wiederholungsplanung für Studierende werden übersichtlicher.

- **Lernziele umbenennen und entfernen** _(Aus Feedback)_ — Titel und Ergebnisse von Lernzielen direkt im Lernplan bearbeiten oder Ziele entfernen. Änderungen erfordern eine neue Freigabe vor der Generierung.
- **Fehlgeschlagene Vorlesungen mit klareren Hinweisen reparieren** _(Aus Feedback)_ — Konflikte mit Prüfpunkten benennen den betroffenen Block und die nötige Korrektur. Ein neuer Reparaturversuch erhält den gespeicherten Fortschritt und ein neues begrenztes Wiederholungsbudget.
- **Lernplankonflikte vor der Erstellung erkennen** _(Aus Feedback)_ — Eine quellenbasierte Prüfung gleicht vorgeschlagene Lernziele mit dem Lernzielumfang ab. Konflikte in freigegebenen Plänen führen vor der Erstellung zurück zur Lernplanprüfung.
- **Generierung ohne Verlust fertiger Vorlesungen fortsetzen** _(Aus Feedback)_ — Gespeicherte Lehrinhalte können nach Erreichen begrenzter Anfragefenster weiterbearbeitet werden. Fertige Entwürfe und die erforderlichen Freigaben bleiben erhalten.
- **Übersichtlichere Übungen und Wiederholungsplanung** — Gestufte Auswahl- und Begründungsversuche erhalten den Übungsfortschritt. Wiederholungspläne bündeln anstehende Aufgaben über Kurse hinweg und bieten private Kalenderexporte.

## [0.7.0](https://github.com/SebastianBoehler/lecture-pilot/releases/tag/v0.7.0) — Guided onboarding and reliable teaching workflows

Released 2026-09-07

A chaptered video introduces LecturePilot from course creation to student practice. This release also brings source-backed authoring, private annotations, focused learning evidence, and more reliable course recovery.

### What changed

- **A guided video introduction** — Watch course creation, publication, and the student workflow with clickable chapters, captions, and English/German step descriptions.
- **Professor intent and reliable course generation** — Approve source-backed learning goals before the authoring agent builds and reviews teaching. Scoped repairs preserve approved intent and completed lectures; changed sources require current goals.
- **Private annotations and focused learning** — Create passage annotations and personalized canvas sections. Supported practice leads to a fresh independent check, while private saved attempts inform later tutor guidance.
- **Retain useful sources without unused uploads** — Confirmed source routing removes unused files while retaining referenced material and source dependencies. Storage-only cleanup preserves the learning plan’s source provenance.
- **Clearer professor and learner workflows** — Course review, publication states, usage history, source access, and generation recovery are easier to follow. Practice submissions and reviewed teaching languages remain tied to the correct course evidence.

### Deutsch

**Geführter Einstieg und zuverlässige Lehrabläufe**

Ein Video mit Kapiteln führt von der Kurserstellung bis zur Übung aus Studierendensicht. Die Version umfasst außerdem quellenbasierte Erstellung, private Kommentare, eigenständige Lernnachweise und zuverlässigere Wiederaufnahme der Kurserstellung.

- **Geführte Videoeinführung** — Kurserstellung, Veröffentlichung und Studierendenansicht mit anklickbaren Kapiteln, Untertiteln und deutschen/englischen Schrittbeschreibungen.
- **Lernziele und zuverlässige Kurserstellung** — Quellenbasierte Lernziele werden vor der Erstellung und Prüfung freigegeben. Gezielte Reparaturen erhalten freigegebene Ziele und fertige Vorlesungen; geänderte Quellen erfordern aktuelle Lernziele.
- **Private Kommentare und fokussiertes Lernen** — Kommentare an Textstellen und persönliche Canvas-Abschnitte erstellen. Nach unterstützter Übung folgt eine neue eigenständige Aufgabe; private gespeicherte Versuche unterstützen spätere Tutorhinweise.
- **Relevante Quellen ohne ungenutzte Uploads aufbewahren** — Die bestätigte Quellenzuordnung entfernt ungenutzte Dateien und erhält referenzierte Materialien und Abhängigkeiten. Reine Speicherbereinigung erhält die Quellenherkunft des Lernplans.
- **Klarere Abläufe für Lehrende und Lernende** — Kursprüfung, Veröffentlichungsstatus, Nutzungshistorie, Quellenzugriff und Wiederaufnahme der Generierung sind leichter nachvollziehbar. Übungsabgaben und geprüfte Sprachvarianten bleiben an die passenden Kursbelege gebunden.

## [0.6.0](https://github.com/SebastianBoehler/lecture-pilot/releases/tag/v0.6.0) — Mixed-format course material with faithful learning artifacts

Released 2026-08-14

LecturePilot now ingests common Office documents, code, notebooks, PDFs, and faculty-specific source trees through one reviewable pipeline. Original slides remain visible, spreadsheets become source-located tables, embedded links are retained safely, and scan-heavy pages are identified for selective OCR without blocking the rest of a course.

### What changed

- **Exact teaching evidence and scoped repairs** _(From feedback)_ — Practice-design proposals select exact source excerpts by ID. Approved checkpoints are assembled by the backend, while section and block repair contracts keep their scope. Supporting evidence reaches the writer and reviewer without exposing hidden assessment questions; professor review remains required.
- **Less friction during course creation** _(From feedback)_ — Optional media review no longer blocks generation. Source proposals and refresh errors show accurate states, navigation labels stay readable, and browser error responses retain repair and retry information. Reading drafts does not consume the generation rate allowance.
- **Office, code, and arbitrary folder structures** _(From feedback)_ — Macro-free PowerPoint, Word, and Excel files join PDF, LaTeX, Markdown, notebooks, and common inert programming-language files. The browser rejects unsupported, unsafe, empty, duplicate, or oversized files before transfer while the server repeats every safety check.
- **Slides, tables, and links stay inspectable** _(From feedback)_ — PowerPoint text, notes, and safe links are grouped with rendered original slides. Excel formulas stay separate from values and appear in sheet/range-located table artifacts; PDF and slide links are retained but never fetched automatically.
- **Selective, capacity-gated OCR** — Scan-heavy PDF pages and image-only slides are detected deterministically and can use an isolated PaddleOCR-VL worker. Native text bypasses OCR; when no worker is available, LecturePilot preserves the page and reports OCR needed instead of inventing content. Production OCR stays disabled until private quality and host-capacity gates pass.
- **Clear processing states and professor enablement** _(From feedback)_ — Source review labels files as converted, preserved, excluded, or OCR needed, and upload preflight names rejected files with a reason. A persistent bilingual walkthrough is paired with a repeatable 30-minute introduction and German/English recording plan for semester onboarding.

### Deutsch

**Gemischte Kursmaterialien als verlässliche Lernartefakte**

LecturePilot verarbeitet jetzt gängige Office-Dokumente, Quellcode, Notebooks, PDFs und fachbereichsspezifische Ordnerstrukturen in einem prüfbaren Ablauf. Originalfolien bleiben sichtbar, Tabellen werden mit Quellenangabe dargestellt, eingebettete Links sicher erhalten und scanlastige Seiten für selektive OCR markiert, ohne den übrigen Kurs zu blockieren.

- **Exakte Lehrbelege und gezielte Reparaturen** _(Aus Feedback)_ — Übungskonzepte wählen exakte Quellenauszüge per ID. Freigegebene Checkpoints werden im Backend zusammengesetzt; Reparaturverträge begrenzen Abschnitte und Blöcke. Ergänzende Belege erreichen Erstellung und Prüfung ohne verborgene Prüfungsfragen; die Freigabe durch Lehrende bleibt erforderlich.
- **Weniger Reibung bei der Kurserstellung** _(Aus Feedback)_ — Die optionale Medienprüfung blockiert die Generierung nicht mehr. Quellenvorschläge und Aktualisierungsfehler zeigen korrekte Zustände, Navigationsbeschriftungen bleiben lesbar und Browserfehler enthalten Reparatur- und Wiederholungshinweise. Das Lesen von Entwürfen verbraucht kein Generierungslimit.
- **Office, Quellcode und beliebige Ordnerstrukturen** _(Aus Feedback)_ — Makrofreie PowerPoint-, Word- und Excel-Dateien ergänzen PDF, LaTeX, Markdown, Notebooks und gängige inerte Programmiersprachen. Der Browser lehnt nicht unterstützte, unsichere, leere, doppelte oder zu große Dateien vor der Übertragung ab; der Server wiederholt jede Sicherheitsprüfung.
- **Folien, Tabellen und Links bleiben prüfbar** _(Aus Feedback)_ — PowerPoint-Text, Notizen und sichere Links werden mit gerenderten Originalfolien gruppiert. Excel-Formeln bleiben von Werten getrennt und erscheinen in Tabellen mit Blatt- und Zellbereichsangabe; PDF- und Folienlinks bleiben erhalten, werden aber nie automatisch abgerufen.
- **Selektive, kapazitätsgeprüfte OCR** — Scanlastige PDF-Seiten und reine Bildfolien werden deterministisch erkannt und können einen isolierten PaddleOCR-VL-Worker nutzen. Nativer Text umgeht OCR; ist kein Worker verfügbar, erhält LecturePilot die Seite und meldet den OCR-Bedarf, statt Inhalte zu erfinden. Produktions-OCR bleibt deaktiviert, bis private Qualitäts- und Host-Kapazitätsprüfungen bestanden sind.
- **Klare Verarbeitungszustände und Einführung für Lehrende** _(Aus Feedback)_ — Die Quellenprüfung kennzeichnet Dateien als konvertiert, im Original erhalten, ausgeschlossen oder OCR-erforderlich; die Upload-Vorprüfung nennt abgelehnte Dateien mit Grund. Ein dauerhaft erreichbarer zweisprachiger Rundgang wird durch eine wiederholbare 30-minütige Einführung und einen deutsch-englischen Aufnahmeplan für den Semesterstart ergänzt.

## [0.5.0](https://github.com/SebastianBoehler/lecture-pilot/releases/tag/v0.5.0) — More reliable course creation and reviewable learning

Released 2026-08-14

LecturePilot now makes course sources easier to identify and ingest, recovers more cleanly from generation failures, and validates each learning draft before lecturers approve its editable design. Revision-bound learner outcomes support later, separately approved evaluation without exposing learner text.

### What changed

- **Source-aware course setup** _(From feedback)_ — Course suggestions show whether they came from Alma or ILIAS and remain usable when one source is temporarily unavailable. Folder uploads exclude unsupported files before transfer, preserve the supported source tree, and retain safe links found in PDFs.
- **Recoverable generation with stronger learning checks** _(From feedback)_ — Lecturers can retry source assignment without uploading again and retry one failed lecture while other work continues. Generated sections require a source-grounded open response, place worked examples before assessment, and use exact draft coordinates for targeted repair.
- **Exact-draft learning-design approval** — Automated learning-design defects must pass validation or targeted repair before a canvas is ready. Lecturers then review and approve the intended outcome, assessments, transfer task, review timing, and prerequisites for that exact draft instead of acknowledging generator diagnostics as a separate task.
- **Revision-bound follow-up records** — Quiz and checkpoint outcomes retain the publication, learning-map, attempt, assistance, and planned-versus-observed follow-up context needed to separate independent work from supported recovery. Preview activity and learner answer text remain excluded.
- **An explicit evaluation boundary** — The documented contract defines delayed changed-task performance as a possible future primary measure and preserves small-cohort privacy. This release makes no efficacy claim and is not a completed study, ethics approval, or production deployment.

### Deutsch

**Zuverlässigere Kurserstellung und prüfbares Lernen**

LecturePilot macht Kursquellen jetzt leichter erkennbar und einlesbar, erholt sich zuverlässiger von Generierungsfehlern und prüft jeden Lernentwurf, bevor Lehrende sein bearbeitbares Lerndesign freigeben. Versionsgebundene Lernergebnisse ermöglichen eine spätere, separat genehmigte Evaluation, ohne Texte von Lernenden offenzulegen.

- **Quellenbewusste Kurseinrichtung** _(Aus Feedback)_ — Kursvorschläge zeigen, ob sie aus Alma oder ILIAS stammen, und bleiben nutzbar, wenn eine Quelle vorübergehend nicht erreichbar ist. Ordner-Uploads schließen nicht unterstützte Dateien vor der Übertragung aus, erhalten die unterstützte Quellstruktur und bewahren sichere Links aus PDFs.
- **Wiederaufnehmbare Generierung mit stärkeren Lernprüfungen** _(Aus Feedback)_ — Lehrende können die Quellenzuordnung ohne erneuten Upload wiederholen und eine fehlgeschlagene Vorlesung erneut starten, während andere Arbeit weiterläuft. Generierte Abschnitte benötigen eine quellengestützte offene Aufgabe, ordnen Beispiele vor Prüfungen an und verwenden exakte Entwurfspositionen für gezielte Reparaturen.
- **Lerndesign-Freigabe für den exakten Entwurf** — Automatisch erkannte Lerndesign-Fehler müssen vor der Freigabe eines Canvas die Validierung oder gezielte Reparatur bestehen. Lehrende prüfen und bestätigen anschließend Lernziel, Aufgaben, Transferaufgabe, Wiederholungszeitpunkt und Voraussetzungen des exakten Entwurfs, statt Generatorhinweise separat abzuhaken.
- **Versionsgebundene Wiederholungsdaten** — Quiz- und Checkpoint-Ergebnisse behalten den Veröffentlichungs-, Lernpfad-, Versuchs-, Unterstützungs- und Wiederholungskontext, um selbstständiges Arbeiten von unterstützter Erholung zu trennen. Vorschauaktivitäten und Antworttexte bleiben ausgeschlossen.
- **Eine klare Evaluationsgrenze** — Der dokumentierte Vertrag beschreibt verzögerte Leistung bei einer veränderten Aufgabe als mögliches zukünftiges Primärmaß und schützt kleine Kohorten. Dieses Release ist kein Wirksamkeitsnachweis, keine abgeschlossene Studie, keine Ethikfreigabe und kein Produktionseinsatz.

## [0.4.0](https://github.com/SebastianBoehler/lecture-pilot/releases/tag/v0.4.0) — Practice exams with solutions and more reliable course creation

Released 2026-07-31

LecturePilot now turns published course material into complete practice exams with printable solutions, gives lecturers control over source routing before generation, and makes interactive study workspaces easier to navigate.

### What changed

- **Practice exams with complete solution review** _(From feedback)_ — Students can answer source-grounded exams online or on paper, see local multiple-choice scoring and full-credit examples for open questions, and download separate exam and solution PDFs at any time. Attempts are not shown to course staff.
- **A focused PPI protocol workflow** _(From feedback)_ — Students connect to PPI only when needed, search the available courses, import one protocol source for an exam, and get clear progress and validation feedback while unsupported files are ignored safely.
- **Review sources before course generation** _(From feedback)_ — A new routing step shows which files become lectures, exam context, or excluded material before any canvas is generated, making varied folders and mixed material sets easier to correct on the first pass.
- **Interactive and notation-rich learning** — Course canvases can render schema-driven charts and process explorers, while practice questions and answers support Markdown, code, and LaTeX without compromising readable print layouts.
- **A focused course study workspace** _(From feedback)_ — Students choose one course workspace and move between lectures, readiness checks, and practice exams through compact study-tool tabs, with clearer profile and course-file views.

### Deutsch

**Übungsprüfungen mit Lösungen und zuverlässigere Kurserstellung**

LecturePilot erstellt aus veröffentlichtem Kursmaterial jetzt vollständige Übungsprüfungen mit druckbaren Lösungen, gibt Lehrenden vor der Generierung Kontrolle über die Quellenzuordnung und macht interaktive Lernbereiche übersichtlicher.

- **Übungsprüfungen mit vollständiger Lösungsauswertung** _(Aus Feedback)_ — Studierende können quellengestützte Prüfungen online oder auf Papier bearbeiten, eine lokale Multiple-Choice-Auswertung und Musterlösungen für offene Fragen ansehen und Prüfungs- sowie Lösungs-PDFs jederzeit getrennt herunterladen. Versuche werden Lehrenden nicht angezeigt.
- **Ein fokussierter Ablauf für PPI-Protokolle** _(Aus Feedback)_ — Studierende verbinden sich nur bei Bedarf mit PPI, durchsuchen verfügbare Kurse, importieren genau eine Protokollquelle für eine Prüfung und erhalten klare Fortschritts- und Validierungshinweise; nicht unterstützte Dateien werden sicher ignoriert.
- **Quellen vor der Kurserstellung prüfen** _(Aus Feedback)_ — Ein neuer Zuordnungsschritt zeigt vor jeder Canvas-Generierung, welche Dateien zu Vorlesungen, Prüfungskontext oder ausgeschlossenem Material werden. Unterschiedliche Ordner und gemischte Materialsammlungen lassen sich so schon im ersten Durchlauf korrigieren.
- **Interaktives Lernen mit präziser Notation** — Kurs-Canvases können schemagesteuerte Diagramme und Prozessansichten darstellen; Übungsfragen und Antworten unterstützen Markdown, Code und LaTeX, ohne die Lesbarkeit gedruckter Prüfungen zu beeinträchtigen.
- **Ein fokussierter Lernbereich pro Kurs** _(Aus Feedback)_ — Studierende wählen einen Kursarbeitsbereich und wechseln über kompakte Lernwerkzeug-Tabs zwischen Vorlesungen, Prüfungschecks und Übungsprüfungen; Profil- und Kursdateiansichten sind zugleich übersichtlicher.

## [0.3.0](https://github.com/SebastianBoehler/lecture-pilot/releases/tag/v0.3.0) — Faster course creation and stronger learning feedback

Released 2026-07-26

LecturePilot now generates course canvases faster and in the selected language, gives students evaluated exam-readiness feedback, and makes learner and lecturer workflows clearer and safer.

### What changed

- **Localized parallel course generation** — Lecturers choose the canvas language before generation, lecture sections are prepared concurrently, and generated guidance follows that language.
- **More dependable recovery and course safety** _(From feedback)_ — Targeted repair now catches more malformed LaTeX and math cases, learning-map gates stay bounded, and deleting a course safely removes stale state.
- **Evaluated exam-readiness practice** — Open answers are evaluated after an attempt with clear feedback and revision guidance, while lecturers can preview the same readiness checks without changing learner progress.
- **A clearer learner account** _(From feedback)_ — Profiles show only learner-owned files, navigation is URL-backed, contextual feedback is easier to send, and restored sessions are validated before protected pages load.
- **Clearer lecturer workflows** — Course setup includes clearer walkthrough guidance, readiness previews are easier to inspect, and updated tutor routing reduces response latency.

### Deutsch

**Schnellere Kurserstellung und stärkeres Lernfeedback**

LecturePilot erstellt Kurs-Canvases jetzt schneller und in der gewählten Sprache, gibt Studierenden bewertetes Feedback zur Prüfungsreife und macht Abläufe für Lernende und Lehrende klarer und sicherer.

- **Lokalisierte parallele Kurserstellung** — Lehrende wählen vor der Generierung die Canvas-Sprache; Vorlesungsabschnitte werden parallel erstellt und die generierten Lernhilfen folgen dieser Sprache.
- **Zuverlässigere Wiederherstellung und Kurssicherheit** _(Aus Feedback)_ — Die gezielte Reparatur erkennt mehr fehlerhafte LaTeX- und Mathematikfälle, Lernpfad-Sperren bleiben begrenzt und beim Löschen eines Kurses werden veraltete Zustände sicher entfernt.
- **Bewertete Übungen zur Prüfungsreife** — Offene Antworten werden nach einem Versuch mit klarem Feedback und Überarbeitungshinweisen bewertet; Lehrende können dieselben Prüfungsreife-Aufgaben ansehen, ohne den Lernfortschritt zu verändern.
- **Ein übersichtlicheres Lernkonto** _(Aus Feedback)_ — Profile zeigen nur Dateien der Lernenden, die Navigation ist URL-basiert, kontextbezogenes Feedback lässt sich leichter senden und wiederhergestellte Sitzungen werden vor dem Laden geschützter Seiten geprüft.
- **Klarere Abläufe für Lehrende** — Die Kurseinrichtung bietet klarere Schritt-für-Schritt-Hinweise, Vorschauen zur Prüfungsreife lassen sich leichter prüfen und eine aktualisierte Tutor-Anbindung verkürzt die Antwortzeit.

## [0.2.1](https://github.com/SebastianBoehler/lecture-pilot/releases/tag/v0.2.1) — Safer course generation and recovery

Released 2026-07-20

Lecture ordering, LaTeX slides, generation progress, and failed canvas drafts are now easier to review and recover.

### What changed

- **Targeted AI repair** _(From feedback)_ — When one generated block fails validation, Retry repairs only that block or section, checks the complete draft again, and preserves unchanged content.
- **Broader LaTeX slide support** — LecturePilot now handles more real-world TeX layouts, including graphics with decimal-style filenames, while keeping compilation isolated.
- **Review lecture order before generation** _(From feedback)_ — Detected lectures follow their source filenames and can be reordered with drag handles or accessible move controls before applying the schedule.
- **Clear generation timing** _(From feedback)_ — The course builder estimates the duration and makes clear that generation continues on the server, so lecturers can leave and return later.

### Deutsch

**Sicherere Kurserstellung und Wiederherstellung**

Vorlesungsreihenfolge, LaTeX-Folien, Generierungsfortschritt und fehlgeschlagene Canvas-Entwürfe lassen sich jetzt leichter prüfen und wiederherstellen.

- **Gezielte KI-Reparatur** _(Aus Feedback)_ — Wenn ein generierter Block die Prüfung nicht besteht, repariert Wiederholen nur diesen Block oder Abschnitt, prüft den vollständigen Entwurf erneut und erhält unveränderte Inhalte.
- **Breitere Unterstützung für LaTeX-Folien** — LecturePilot verarbeitet jetzt mehr praxisnahe TeX-Strukturen, einschließlich Grafiken mit dezimalartigen Dateinamen, und hält die Kompilierung weiterhin isoliert.
- **Vorlesungsreihenfolge vor der Generierung prüfen** _(Aus Feedback)_ — Erkannte Vorlesungen folgen ihren Quelldateinamen und können vor dem Übernehmen des Zeitplans per Ziehgriff oder zugänglichen Verschiebeschaltflächen sortiert werden.
- **Klare Generierungsdauer** _(Aus Feedback)_ — Die Kurserstellung schätzt die Dauer und weist darauf hin, dass die Generierung auf dem Server weiterläuft, sodass Lehrende später zurückkehren können.

## [0.2.0](https://github.com/SebastianBoehler/lecture-pilot/releases/tag/v0.2.0) — A complete pilot flow for students and lecturers

Released 2026-07-13

University sign-in, course maintenance, adaptive tutoring, and lecturer previews now work as one connected experience.

### What changed

- **University accounts and courses** — Students and lecturers sign in through Alma. LecturePilot uses their verified role, preloads profile details, and shows courses from Alma and ILIAS with their source.
- **Courses can grow during the semester** _(From feedback)_ — Lecturers can add new lecture material to an existing course, review detected lectures, and remove unwanted lectures before generation without rebuilding the course.
- **A private student preview for lecturers** — Lecturers can open published lectures as a student, use the tutor, and test progress and memory without accessing or changing a real student's workspace.
- **More adaptive study guidance** — A short calibration, one recommended next study step, evidence-based tutor guidance, and transparent memory controls keep the experience focused on demonstrated understanding.
- **Clearer lecturer oversight** — Course performance and model usage are visible in dedicated views while private learner chats and workspaces remain separated.

### Deutsch

**Ein vollständiger Pilotablauf für Studierende und Lehrende**

Uni-Anmeldung, Kurspflege, adaptives Tutoring und die Vorschau für Lehrende greifen jetzt als ein zusammenhängender Ablauf ineinander.

- **Uni-Konten und Kurse** — Studierende und Lehrende melden sich über Alma an. LecturePilot übernimmt die verifizierte Rolle und Profildaten und zeigt Kurse aus Alma und ILIAS mit ihrer Quelle.
- **Kurse können im Semester weiterwachsen** _(Aus Feedback)_ — Lehrende können neue Unterlagen zu einem bestehenden Kurs ergänzen, erkannte Vorlesungen prüfen und unerwünschte Vorlesungen vor der Generierung entfernen, ohne den Kurs neu aufzubauen.
- **Eine private Studierendenansicht für Lehrende** — Lehrende können veröffentlichte Vorlesungen wie Studierende öffnen und Tutor, Fortschritt und Erinnerungen testen, ohne auf den Arbeitsbereich echter Studierender zuzugreifen.
- **Adaptivere Lernbegleitung** — Eine kurze Kalibrierung, ein empfohlener nächster Lernschritt, evidenzbasierte Tutor-Hinweise und transparente Erinnerungskontrollen richten das Lernen am gezeigten Verständnis aus.
- **Besserer Überblick für Lehrende** — Kursfortschritt und Modellnutzung sind in eigenen Ansichten sichtbar, während private Chats und Arbeitsbereiche der Studierenden getrennt bleiben.

## [0.1.0](https://github.com/SebastianBoehler/lecture-pilot/releases/tag/v0.1.0) — The first LecturePilot foundation

Released 2026-07-08

The initial pilot connected course material, structured learning canvases, and a source-aware AI tutor.

### What changed

- **Course-aware learning workspaces** — Lecture material becomes a structured canvas with explanations, original slides, quizzes, checkpoints, and source references.
- **A tutor that works inside the course** — The tutor can explain, highlight, check understanding, and add learner-owned notes while staying inside authorized lecture material.
- **Tools for lecturers** — Lecturers can upload material, review generated lectures, publish selected content, and inspect course-level learning signals.
- **Private learner state by design** — Course sources, professor-approved canvases, and each learner's progress, notes, and memory are stored as separate layers.

### Deutsch

**Das erste LecturePilot-Fundament**

Der erste Pilot verband Kursmaterialien, strukturierte Lernansichten und einen quellenbasierten KI-Tutor.

- **Kursbezogene Lernarbeitsbereiche** — Vorlesungsmaterial wird zu einer strukturierten Lernansicht mit Erklärungen, Originalfolien, Quizzen, Checkpoints und Quellenangaben.
- **Ein Tutor, der im Kurs arbeitet** — Der Tutor kann erklären, hervorheben, Verständnis prüfen und eigene Lernnotizen ergänzen, bleibt dabei aber innerhalb freigegebener Vorlesungsmaterialien.
- **Werkzeuge für Lehrende** — Lehrende können Materialien hochladen, generierte Vorlesungen prüfen, ausgewählte Inhalte veröffentlichen und Lernsignale auf Kursebene einsehen.
- **Private Lernstände von Grund auf** — Kursquellen, von Lehrenden freigegebene Lernansichten sowie Fortschritt, Notizen und Erinnerungen einzelner Lernender werden als getrennte Ebenen gespeichert.
