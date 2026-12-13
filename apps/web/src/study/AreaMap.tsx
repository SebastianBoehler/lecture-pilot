import type { CSSProperties } from "react";
import { useI18n } from "../i18n/i18n";
import { type Area, hue } from "./areas";
import { percent } from "./ui";

type Props = { areas: Area[]; selected: string; choose: (id: string) => void; lang?: string };
// Area titles are in the course language; `lang` lets the browser hyphenate them correctly.
export function AreaMap({ areas, selected, choose, lang }: Props) {
  const { t } = useI18n();
  const weighted = areas.filter((a) => a.exam_weight > 0);
  if (!weighted.length) return null;
  return (
    <div className="area-map" role="group" aria-label={t("study.map")}>
      <Tiles areas={weighted} selected={selected} choose={choose} lang={lang} />
    </div>
  );
}

// Split near half the weight along the longer axis. Each leaf keeps its share of the parent.
function Tiles({ areas, selected, choose, lang }: Props) {
  if (areas.length === 1) {
    const [a] = areas;
    const weight = percent(a.exam_weight);
    return (
      <div className="area-cell">
        <button
          data-area={hue(a)}
          className="area-tile"
          title={a.title + " " + weight}
          aria-label={a.title + " " + weight}
          aria-pressed={a.id === selected}
          onClick={() => choose(a.id === selected ? "" : a.id)}
        >
          <strong lang={lang}>{a.title}</strong>
          <span>{weight}</span>
        </button>
      </div>
    );
  }
  const total = areas.reduce((sum, a) => sum + a.exam_weight, 0);
  let count = 1,
    part = areas[0].exam_weight;
  while (count < areas.length - 1 && part + areas[count].exam_weight / 2 < total / 2)
    part += areas[count++].exam_weight;
  const fraction = part / total;
  const tracks = [fraction, 1 - fraction].map((x) => "minmax(0," + x + "fr)").join(" ");
  return (
    <div className="area-split">
      <div className="area-tracks" style={{ "--shares": tracks } as CSSProperties}>
        <Tiles areas={areas.slice(0, count)} selected={selected} choose={choose} lang={lang} />
        <Tiles areas={areas.slice(count)} selected={selected} choose={choose} lang={lang} />
      </div>
    </div>
  );
}
