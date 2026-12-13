// The assisted-help consent shared by answers, text chat and voice.
import { useCopy } from "./ui";

export function Consent({
  accept,
  tutor = false,
  count,
}: {
  accept: () => void;
  tutor?: boolean;
  count?: number; // voice: every unanswered problem in the course the help applies to
}) {
  const c = useCopy();
  return (
    <div className="row">
      <span>
        {c(
          "Help before you commit counts as assisted practice. You cannot earn independent credit.",
          "Hilfe vor der Abgabe zählt als unterstützte Übung. Du erhältst keinen Nachweis für selbstständiges Lösen.",
        )}
        {count
          ? " " +
            (count === 1
              ? c("This applies to 1 unanswered problem in this course.", "Das gilt für 1 offene Aufgabe in diesem Kurs.") // prettier-ignore
              : c(`This applies to ${count} unanswered problems in this course.`, `Das gilt für ${count} offene Aufgaben in diesem Kurs.`)) // prettier-ignore
          : null}
      </span>
      <button onClick={accept}>
        {tutor
          ? c("Open assisted tutor", "Tutor mit Hilfe öffnen")
          : c("Continue with assistance", "Mit Hilfe fortfahren")}
      </button>
    </div>
  );
}
