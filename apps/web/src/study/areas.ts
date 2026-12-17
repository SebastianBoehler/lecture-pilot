import { useEffect, useRef } from "react";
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
  const generating = useRef<string | null>(null);
  useEffect(() => {
    if (enabled && job.data && "status" in job.data) generating.current = path;
    else if (areas && generating.current === path) {
      generating.current = null;
      void client.invalidateQueries({ queryKey: [path + "/concepts"] });
    }
  }, [areas, enabled, job.data, path, client]);
  return areas ?? [];
}

export function hue(area?: Area) {
  return area && area.order % 6;
}
