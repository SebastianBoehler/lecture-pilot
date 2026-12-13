import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useI18n } from "../i18n/i18n";
import { id, knowledge, write } from "./api";
import type { Area } from "./areas";
import { Problem } from "./ui";

export function AreaEditor({ cid, area }: { cid: string; area: Area }) {
  const { t } = useI18n();
  const client = useQueryClient();
  const [title, set] = useState(area.title);
  const path = knowledge(cid) + "/areas";
  const edit = useMutation({
    mutationFn: () => write(path + "/" + id(area.id), { title: title.trim() }, "PATCH"),
    onSuccess: () => client.invalidateQueries({ queryKey: [path] }),
  });
  return (
    <div className="row">
      <input aria-label={t("study.areaName")} value={title} onChange={(e) => set(e.target.value)} />
      <button
        disabled={edit.isPending || !title.trim() || title.trim() === area.title}
        onClick={() => edit.mutate()}
      >
        {t("study.rename")}
      </button>
      <Problem error={edit.error} />
    </div>
  );
}
