import { useMutation } from "@tanstack/react-query";
import { write } from "./api";
import { Problem, useCopy } from "./ui";

export function DailyBudget({ minutes, refresh }: { minutes: number; refresh: () => unknown }) {
  const c = useCopy();
  const save = useMutation({
    mutationFn: (daily_minutes: number) =>
      write(
        "/study/settings",
        { daily_minutes, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone },
        "PUT",
      ),
    onSuccess: () => {
      void refresh();
    },
  });
  return (
    <details>
      <summary>{c("Daily budget", "Tagesbudget")}</summary>
      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          save.mutate(Number(new FormData(e.currentTarget).get("minutes")));
        }}
      >
        <label>
          {c("Daily minutes", "Minuten pro Tag")}{" "}
          <input
            key={minutes}
            type="number"
            min={0}
            max={1440}
            required
            name="minutes"
            defaultValue={minutes}
          />
        </label>
        <button disabled={save.isPending}>{c("Save budget", "Budget speichern")}</button>
      </form>
      <Problem error={save.error} />
    </details>
  );
}
