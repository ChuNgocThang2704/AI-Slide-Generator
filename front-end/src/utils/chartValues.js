// How a chart's numbers are shown. The AI service stores percentages as fractions with
// `is_percent: true` (45% -> 0.45, unit "percent"); people read and type them as 45%. This turns any
// stored chart into the numbers a person sees, and the unit label to put after them, so the canvas,
// the data editor and the PowerPoint export all show "45%" and never "0.45 percent".

const PLAIN_UNITS = new Set(['', 'number', 'numbers', 'count', 'value', 'values', 'currency']);
const PERCENT_UNITS = new Set(['percent', 'percentage', '%', 'pct']);

const round = (value) => Math.round(value * 1e6) / 1e6;

function seriesValues(chart) {
  const raw = Array.isArray(chart?.series) && chart.series.length
    ? chart.series
    : Array.isArray(chart?.datasets) && chart.datasets.length
      ? chart.datasets
      : [{ values: chart?.values || [] }];
  return raw.flatMap((item) => (item?.values || item?.data || []).map((value) => Number(value) || 0));
}

/** { percent, scale, suffix }: multiply stored values by `scale` and append `suffix` to show them. */
export function chartValueFormat(chart) {
  const unit = String(chart?.unit ?? '').trim();
  const lower = unit.toLowerCase();
  const percent = Boolean(chart?.is_percent) || PERCENT_UNITS.has(lower);
  if (percent) {
    // unit "%" without is_percent is this app's own saved form, already on a 0..100 scale (0.5 means
    // 0.5%). The AI's form (is_percent / "percent") holds fractions when every value is within 0..1.
    const ownForm = unit === '%' && !chart?.is_percent;
    const values = seriesValues(chart);
    const fractions = !ownForm && values.length > 0 && values.every((value) => Math.abs(value) <= 1);
    return { percent: true, scale: fractions ? 100 : 1, suffix: '%' };
  }
  return { percent: false, scale: 1, suffix: PLAIN_UNITS.has(lower) ? '' : ` ${unit}` };
}

/** A stored value as people read it (0.45 -> 45 for a percent chart). */
export function displayValue(value, format) {
  return round((Number(value) || 0) * (format?.scale || 1));
}

/** The text of one value with its unit: "45%", "120 tỷ đồng", "7". */
export function formatChartValue(value, format) {
  const shown = displayValue(value, format);
  return `${shown.toLocaleString('vi-VN', { maximumFractionDigits: 2 })}${format?.suffix || ''}`;
}

/**
 * The chart rewritten in the units people see: percent values on a 0..100 scale with unit "%".
 * Saved after an edit so a typed "50" sits beside 45, 58... and never beside 0.45.
 */
export function normalizeChartUnits(chart) {
  if (!chart || typeof chart !== 'object') return chart;
  const format = chartValueFormat(chart);
  if (!format.percent) return chart;
  const scaleList = (list) => (Array.isArray(list) ? list.map((value) => displayValue(value, format)) : list);
  const next = { ...chart, unit: '%', is_percent: false };
  if (Array.isArray(chart.values)) next.values = scaleList(chart.values);
  if (Array.isArray(chart.series)) {
    next.series = chart.series.map((item) => (item && typeof item === 'object'
      ? { ...item, ...(Array.isArray(item.values) ? { values: scaleList(item.values) } : {}), ...(Array.isArray(item.data) ? { data: scaleList(item.data) } : {}) }
      : item));
  }
  if (Array.isArray(chart.datasets)) {
    next.datasets = chart.datasets.map((item) => (item && typeof item === 'object' && Array.isArray(item.data)
      ? { ...item, data: scaleList(item.data) }
      : item));
  }
  return next;
}
