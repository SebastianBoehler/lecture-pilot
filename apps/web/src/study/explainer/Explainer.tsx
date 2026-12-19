import { useMemo, useState, type CSSProperties } from "react";
import { useI18n } from "../../i18n/i18n";
import { Text } from "../AnswerEditor";
import { evaluateIn, type PlotEnv } from "../plotTree";
import { useCopy } from "../ui";
import { geometry, random, seedOf, yValues, type Geometry } from "./compute";
import ExplainerPlot from "./ExplainerPlot";
import { fit, formatValue } from "./scale";
import type { ExplainerSpec } from "./spec";
import "./explainer.css";

type Props = { id: string; spec: ExplainerSpec; title?: string; prompt?: string; insight: string };
const RANDOM = new Set(["samples", "series", "intervals"]);

/** Round outward to 1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8 × 10^k so small changes keep the axis. */
function nice(v: number): number {
  if (v === 0) return 0;
  if (v < 0) return -nice(-v);
  const magnitude = 10 ** Math.floor(Math.log10(v));
  const m = [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((k) => k * magnitude >= v * (1 - 1e-9));
  return (m ?? 10) * magnitude;
}

function extra(g: Geometry, c: (en: string, de: string) => string, locale: string): string {
  const f = (v: number) => formatValue(v, locale);
  if (g.kind === "area") return `= ${f(g.value)}`;
  if (g.kind === "stems" && g.sum !== null)
    return `${g.range && g.range[0] === g.range[1] ? "" : "Σ "}= ${f(g.sum)}`;
  if (g.kind === "samples") return `n = ${g.n}`;
  if (g.kind === "series" && g.batches.length)
    return c(`${g.batches.length} batches`, `${g.batches.length} Batches`);
  if (g.kind === "intervals" && g.truth !== null)
    return c(
      `${g.covered} of ${g.rows.length} cover it`,
      `${g.covered} von ${g.rows.length} überdecken ihn`,
    );
  return "";
}

export default function Explainer({ id, spec, title, prompt, insight }: Props) {
  const c = useCopy();
  const { locale } = useI18n();
  const initial = useMemo(
    () => Object.fromEntries(spec.parameters.map((p) => [p.name, p.value])),
    [spec],
  );
  const [env, setEnv] = useState<PlotEnv>(initial);
  const [round, setRound] = useState(0);
  const [shown, setShown] = useState(false);
  const layers = useMemo(() => {
    const rand = random(seedOf(id, round));
    let tone = 0;
    return spec.layers.map((layer) => {
      const g = geometry(layer, spec, env, rand);
      return { g, tone: g.kind === "marker" || g.kind === "level" ? 0 : (tone++ % 3) + 1 };
    });
  }, [id, spec, env, round]);
  const fitted = fit(layers.flatMap((l) => yValues(l.g)));
  const y: [number, number] = [spec.y_min ?? nice(fitted[0]), spec.y_max ?? nice(fitted[1])];
  const readouts = spec.readouts.map((r) => ({ label: r.label, value: evaluateIn(r.tree, env) }));
  const legend = layers
    .filter((l) => l.tone > 0)
    .flatMap(({ g, tone }) => {
      const item = { label: g.label, tone, note: extra(g, c, locale) };
      if (g.kind !== "series" || !g.batches.length) return [item];
      return [item, { label: c("Batch means", "Batch-Mittelwerte"), tone: 2, note: "" }];
    });
  const changed = spec.parameters.some((p) => env[p.name] !== p.value);
  const values = spec.parameters.map((p) => `${p.label} = ${formatValue(env[p.name], locale)}`);
  const summary = [title, ...values, ...legend.map((l) => `${l.label} ${l.note}`)]
    .filter(Boolean)
    .join("; ");
  return (
    <figure className="explainer" aria-label={title}>
      {title && <h3 className="ex-title">{title}</h3>}
      {prompt && (
        <div className="ex-prompt">
          <Text text={prompt} />
        </div>
      )}
      <div className="ex-workbench">
        <div className="ex-canvas">
          <ExplainerPlot
            layers={layers}
            x={[spec.x_min, spec.x_max]}
            y={y}
            xLabel={spec.x_label}
            yLabel={spec.y_label}
            label={summary}
            locale={locale}
          />
          {legend.length > 0 && (
            <ul className="ex-legend">
              {legend.map(({ label, tone, note }, i) => (
                <li key={i}>
                  <span className={`ex-swatch ex-bg-${tone}`} aria-hidden="true" />
                  {label}
                  {note && <strong> {note}</strong>}
                </li>
              ))}
            </ul>
          )}
        </div>
        {(spec.parameters.length > 0 || layers.some((l) => RANDOM.has(l.g.kind))) && (
          <div className="ex-controls">
            {spec.parameters.map((p) => (
              <label key={p.name} className="ex-slider">
                <span>
                  {p.label}
                  <output>{formatValue(env[p.name], locale)}</output>
                </span>
                <input
                  type="range"
                  aria-label={p.label}
                  min={p.min}
                  max={p.max}
                  step={p.step}
                  value={env[p.name]}
                  aria-valuetext={formatValue(env[p.name], locale)}
                  style={
                    {
                      "--fill": `${(100 * (env[p.name] - p.min)) / (p.max - p.min)}%`,
                    } as CSSProperties
                  }
                  onChange={(e) => setEnv({ ...env, [p.name]: Number(e.target.value) })}
                />
              </label>
            ))}
            <div className="ex-actions">
              {layers.some((l) => RANDOM.has(l.g.kind)) && (
                <button type="button" onClick={() => setRound(round + 1)}>
                  {c("New draws", "Neu ziehen")}
                </button>
              )}
              {changed && (
                <button type="button" onClick={() => setEnv(initial)}>
                  {c("Reset", "Zurücksetzen")}
                </button>
              )}
            </div>
          </div>
        )}
      </div>
      <figcaption className="ex-result" aria-live="polite">
        {readouts.length > 0 && (
          <dl className="ex-readouts">
            {readouts.map((r, i) => (
              <div key={i}>
                <dt>{r.label}</dt>
                <dd>{formatValue(r.value, locale)}</dd>
              </div>
            ))}
          </dl>
        )}
        {shown ? (
          <div className="ex-insight">
            <Text text={insight} />
          </div>
        ) : (
          <button type="button" className="ex-reveal" onClick={() => setShown(true)}>
            {c("What to notice", "Was du sehen solltest")}
          </button>
        )}
      </figcaption>
    </figure>
  );
}
