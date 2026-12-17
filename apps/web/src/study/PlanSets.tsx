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
    mutationFn: ({ course_id, delivery }: { course_id: string; delivery: "paper" | "browser" }) =>
      write<{ worksheet_id: string }>("/study/today/worksheet", {
        course_id,
        delivery,
        timezone: zone(),
      }),
    onSuccess: ({ worksheet_id }) => resume(worksheet_id),
  });
  const titles = new Map(courses.map((day) => [day.course_id, day.title]));
  const sheets = new Map<string, Sheet>();
  for (const sheet of list.data?.worksheets ?? []) {
    if (!cid || sheet.course_id === cid) sheets.set(sheet.worksheet_id, sheet);
  }
  for (const day of courses)
    if (day.open_worksheet_id)
      sheets.set(day.open_worksheet_id, {
        course_id: day.course_id,
        worksheet_id: day.open_worksheet_id,
      });
  const current = new Set(courses.map((day) => day.next_action?.worksheet_id));
  const awaiting = new Map<string, Sheet>();
  for (const sheet of reviews.data?.worksheets ?? []) {
    if (cid && sheet.course_id !== cid) continue;
    sheets.delete(sheet.worksheet_id);
    awaiting.set(sheet.worksheet_id, sheet);
  }
  const printable = courses.filter(
    (day) =>
      day.next_action?.kind === "entry" &&
      !day.next_action.beyond_today &&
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
      {courses.map((day) =>
        day.review_mock_ids?.map((mid, i) => (
          <button
            key={mid}
            onClick={() => go({ view: "mock", courseId: day.course_id, mockId: mid })}
          >
            {c("Review mock exam", "Probeklausur nachbereiten")}
            {day.review_mock_ids!.length > 1 && " " + (i + 1)}
            {!cid && " · " + day.title}
          </button>
        )),
      )}
      {[...awaiting, ...sheets]
        .filter(([wid]) => !current.has(wid))
        .map(([wid, sheet]) => (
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
          <div key={day.course_id} className="row">
            <button
              disabled={worksheet.isPending}
              onClick={() => worksheet.mutate({ course_id: day.course_id, delivery: "paper" })}
            >
              {c("Print today's set", "Heutige Aufgaben drucken")}
              {!cid && " · " + day.title}
            </button>
            <button
              disabled={worksheet.isPending}
              onClick={() => worksheet.mutate({ course_id: day.course_id, delivery: "browser" })}
            >
              {c("Answer today's set on screen", "Heutige Aufgaben am Bildschirm lösen")}
              {!cid && " · " + day.title}
            </button>
          </div>
        ))}
      <Problem error={reviews.error} retry={reviews.refetch} />
      <Problem error={list.error} retry={list.refetch} />
      <Problem error={worksheet.error} />
    </>
  );
}
