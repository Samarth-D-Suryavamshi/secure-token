export type Metric = { key: string; formula: string; numerator: number; denominator: number; value: number | null };

/** A KPI ratio as "NN% (num/den)"; an empty denominator is "n/a", never 0%. */
export function formatMetric(metric: Metric | undefined): string {
  if (!metric || metric.value === null) return "n/a";
  return `${Math.round(metric.value * 100)}% (${metric.numerator}/${metric.denominator})`;
}
