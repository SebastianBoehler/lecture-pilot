export type Scale = ((v: number) => number) & { ticks: (count: number) => number[] };

export function linear([d0, d1]: [number, number], [r0, r1]: [number, number]): Scale {
  const span = d1 - d0 || 1;
  const scale = ((v: number) => r0 + ((v - d0) / span) * (r1 - r0)) as Scale;
  scale.ticks = (count) => niceTicks(Math.min(d0, d1), Math.max(d0, d1), count);
  return scale;
}

/** "Nice" tick values (1, 2, 5 × 10^k) inside [min, max]. */
export function niceTicks(min: number, max: number, count: number): number[] {
  if (!(max > min)) return [min];
  const raw = (max - min) / Math.max(1, count);
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const r = raw / magnitude;
  const step = (r >= 7.07 ? 10 : r >= 3.16 ? 5 : r >= 1.41 ? 2 : 1) * magnitude;
  const ticks: number[] = [];
  for (let v = Math.ceil(min / step - 1e-9) * step; v <= max + step * 1e-9; v += step)
    ticks.push(Number(v.toPrecision(12)));
  return ticks;
}

/** Fit a domain around values, padded, ignoring isolated extremes beyond `cap`. */
export function fit(values: number[], cap = 1e5): [number, number] {
  const finite = values.filter((v) => Number.isFinite(v) && Math.abs(v) <= cap);
  if (!finite.length) return [0, 1];
  let lo = Math.min(...finite);
  let hi = Math.max(...finite);
  if (lo === hi) [lo, hi] = [lo - 1, hi + 1];
  const pad = (hi - lo) * 0.06;
  return [lo < 0 || lo - pad >= 0 ? lo - pad : 0, hi + pad];
}

/** Compact number for labels: up to 4 significant digits, no trailing zeros. */
export function formatValue(v: number, locale: string): string {
  if (!Number.isFinite(v)) return "–";
  const abs = Math.abs(v);
  const digits = abs >= 1e5 || (abs > 0 && abs < 1e-3) ? { notation: "scientific" as const } : {};
  return new Intl.NumberFormat(locale, { maximumSignificantDigits: 4, ...digits }).format(v);
}
