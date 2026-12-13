import { useEffect } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { knowledge } from "./api";
import { useJob } from "./query";

export type Area = {
  id: string;
  title: string;
  order: number;
  exam_weight: number;
  concept_count: number;
};
type Areas = { areas: Area[] } | { status: "generating" };
export function useAreas(cid: string, enabled = true) {
  const path = knowledge(cid);
  const client = useQueryClient();
  const job = useJob<Areas>(path + "/areas", (v) => "status" in v, enabled);
  const areas =
    enabled && !job.error && job.data && "areas" in job.data ? job.data.areas : undefined;
  const ready = !!areas?.length;
  useEffect(() => {
    if (ready) void client.invalidateQueries({ queryKey: [path + "/concepts"] });
  }, [ready, path, client]);
  return areas ?? [];
}

export function hue(area?: Area) {
  return area && area.order % 6;
}
