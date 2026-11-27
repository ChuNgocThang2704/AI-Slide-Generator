import test from 'node:test';
import assert from 'node:assert/strict';
import { chartValueFormat, formatChartValue, normalizeChartUnits } from '../src/utils/chartValues.js';

const aiPercent = { unit: 'percent', is_percent: true, labels: ['Q1', 'Q2'], values: [0.45, 0.58], series: [{ name: 'A', values: [0.45, 0.58] }] };

test('AI percent fractions are shown as whole percentages', () => {
  const format = chartValueFormat(aiPercent);
  assert.deepEqual(format, { percent: true, scale: 100, suffix: '%' });
  assert.equal(formatChartValue(0.45, format), '45%');
  assert.equal(formatChartValue(0.050499999999999996, format), '5,05%');
});

test('percent values already on a 0..100 scale are not multiplied again', () => {
  const format = chartValueFormat({ unit: 'percent', is_percent: true, values: [45, 58] });
  assert.equal(format.scale, 1);
  assert.equal(formatChartValue(45, format), '45%');
});

test('plain unit words are not printed after the number, real units are', () => {
  assert.equal(chartValueFormat({ unit: 'number', values: [1, 2] }).suffix, '');
  assert.equal(chartValueFormat({ unit: 'currency', values: [1, 2] }).suffix, '');
  assert.equal(chartValueFormat({ unit: 'tỷ đồng', values: [1, 2] }).suffix, ' tỷ đồng');
});

test('normalising rewrites fractions once and is stable afterwards', () => {
  const once = normalizeChartUnits(aiPercent);
  assert.deepEqual(once.series[0].values, [45, 58]);
  assert.deepEqual(once.values, [45, 58]);
  assert.equal(once.unit, '%');
  assert.equal(once.is_percent, false);
  assert.deepEqual(normalizeChartUnits(once).series[0].values, [45, 58]);
  // small saved percentages (0.5%) stay 0.5 instead of turning into 50
  const small = { unit: '%', is_percent: false, values: [0.5, 0.8] };
  assert.equal(chartValueFormat(small).scale, 1);
  assert.deepEqual(normalizeChartUnits(small).values, [0.5, 0.8]);
});

test('non-percent charts pass through unchanged', () => {
  const chart = { unit: 'number', values: [120, 80] };
  assert.equal(normalizeChartUnits(chart), chart);
});
