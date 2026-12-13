import { useMutation } from "@tanstack/react-query";
import type { Go } from "../shell/appRoute";
import { write } from "./api";
import { useRead, zone } from "./query";
import type { Allocation, Entry, Mode } from "./types";
import { Problem, useCopy } from "./ui";

export function setMode(
  mode: Entry["mode"],
): mode is Extract<Mode, "mock" | "sealed_mock" | "worksheet"> {
  return mode === "mock" || mode === "sealed_mock" || mode === "worksheet";
}

type Sheet = { worksheet_id: string; course_id: string; plan_date?: string };
export function PlanSets({
  cid,
  date,
  courses,
  go,
}: {
  cid?: string;
  date: string;
  courses: Allocation[];
  go: Go;
}) {
  const c = useCopy();
  const list = useRead<{ worksheets: Sheet[] }>("/study/worksheets?status=open");
  const reviews = useRead<{ worksheets: Sheet[] }>("/study/worksheets?status=awaiting_review");
  const resume = (worksheetId: string) => go({ view: "worksheet", worksheetId });
  const worksheet = useMutation({
    mutationFn: (course_id: string) =>
      write<{ worksheet_id: string }>("/study/today/worksheet", { course_id, timezone: zone() }),
    onSuccess: ({ worksheet_id }) => resume(worksheet_id),
  });
  const titles = new Map(courses.map((day) => [day.course_id, day.title]));
  const sheets = new Map<string, Sheet>();
  for (const sheet of list.data?.worksheets ?? []) {
    if (!cid || sheet.course_id === cid) sheets.set(sheet.worksheet_id, sheet);
  }
  const mocks = new Map<string, { courseId: string; mockId: string }>();
  for (const day of courses) {
    function addSheet(wid: string) {
      if (!sheets.has(wid)) sheets.set(wid, { worksheet_id: wid, course_id: day.course_id });
    }
    if (day.open_worksheet_id) addSheet(day.open_worksheet_id);
    for (const e of [...day.entries, ...day.pending]) {
      if (e.kind !== "resume") continue;
      if (e.worksheet_id) addSheet(e.worksheet_id);
      if (e.mock_id)
        mocks.set(day.course_id + "/" + e.mock_id, { courseId: day.course_id, mockId: e.mock_id });
    }
  }
  const awaiting = new Map<string, Sheet>();
  for (const sheet of reviews.data?.worksheets ?? []) {
    if (cid && sheet.course_id !== cid) continue;
    sheets.delete(sheet.worksheet_id);
    awaiting.set(sheet.worksheet_id, sheet);
  }
  const printable = courses.filter(
    (day) =>
      ![...sheets.values()].some(
        (sheet) =>
          sheet.course_id === day.course_id && (!sheet.plan_date || sheet.plan_date === date),
      ) &&
      day.entries.some(
        (e) =>
          e.item_ids.length &&
          e.kind !== "resume" &&
          e.mode &&
          e.mode !== "lesson" &&
          !setMode(e.mode) &&
          e.kind !== "mock" &&
          e.kind !== "sealed_mock" &&
          !e.mock_id &&
          !e.worksheet_id,
      ),
  );
  return (
    <>
      {[...mocks].map(([key, target]) => (
        <button key={key} onClick={() => go({ view: "mock", ...target })}>
          {c("Resume exam", "Prüfung fortsetzen")} · {titles.get(target.courseId)}
        </button>
      ))}
      {[...awaiting, ...sheets].map(([wid, sheet]) => (
        <button key={wid} onClick={() => resume(wid)}>
          {awaiting.has(wid)
            ? c("Finish reviewing", "Bewertung abschließen")
            : c("Resume worksheet", "Aufgabenblatt fortsetzen")}
          {!cid && titles.has(sheet.course_id) && " · " + titles.get(sheet.course_id)}
          {sheet.plan_date && " · " + sheet.plan_date}
        </button>
      ))}
      {list.data &&
        printable.map((day) => (
          <button
            key={day.course_id}
            disabled={worksheet.isPending}
            onClick={() => worksheet.mutate(day.course_id)}
          >
            {c("Print today's set", "Heutige Aufgaben drucken")}
            {!cid && " · " + day.title}
          </button>
        ))}
      <Problem error={reviews.error} retry={reviews.refetch} />
      <Problem error={list.error} retry={list.refetch} />
      <Problem error={worksheet.error} />
    </>
  );
}
