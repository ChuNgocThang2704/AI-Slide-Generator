import test from 'node:test';
import assert from 'node:assert/strict';
import { limitChanges, limitFormOf, planFeatureLines, planPackageOf, UNLIMITED } from '../src/utils/packageLimits.js';

const pro = {
  id: 'p1', code: 'PRO', billingCycle: 0,
  features: [
    { featureKey: 'MAX_SLIDES_PER_DAY', featureValue: 10 },
    { featureKey: 'MAX_SLIDES_PER_DECK', featureValue: 30 },
    { featureKey: 'MAX_IMAGES_PER_SLIDE', featureValue: 15 },
    { featureKey: 'MAX_CHARS_PER_DECK', featureValue: 100000 },
    { featureKey: 'MAX_REVISIONS_PER_DAY', featureValue: 10 },
    { featureKey: 'ALLOW_CUSTOM_TEMPLATE', featureValue: 0 },
  ],
};

test('the form holds only the limits the package has', () => {
  const form = limitFormOf(pro);
  assert.equal(form.MAX_SLIDES_PER_DAY, '10');
  assert.equal(form.ALLOW_CUSTOM_TEMPLATE, false);
  assert.equal('MAX_SLIDES_TOTAL' in form, false);
});

test('only changed limits are sent', () => {
  const form = { ...limitFormOf(pro), MAX_REVISIONS_PER_DAY: '15', ALLOW_CUSTOM_TEMPLATE: true };
  assert.deepEqual(limitChanges(form, pro), { features: { MAX_REVISIONS_PER_DAY: 15, ALLOW_CUSTOM_TEMPLATE: 1 } });
  assert.deepEqual(limitChanges(limitFormOf(pro), pro), { features: {} });
});

test('invalid limits are refused with the field', () => {
  assert.equal(limitChanges({ ...limitFormOf(pro), MAX_SLIDES_PER_DECK: '0' }, pro).key, 'MAX_SLIDES_PER_DECK');
  assert.equal(limitChanges({ ...limitFormOf(pro), MAX_REVISIONS_PER_DAY: '-1' }, pro).key, 'MAX_REVISIONS_PER_DAY');
  assert.equal(limitChanges({ ...limitFormOf(pro), MAX_REVISIONS_PER_DAY: '2.5' }, pro).key, 'MAX_REVISIONS_PER_DAY');
  assert.equal(limitChanges({ ...limitFormOf(pro), MAX_CHARS_PER_DECK: '' }, pro).key, 'MAX_CHARS_PER_DECK');
  assert.equal(limitChanges({ ...limitFormOf(pro), MAX_REVISIONS_PER_DAY: '0' }, pro).error, undefined);
});

test('pricing card lines follow the configured limits', () => {
  const lines = planFeatureLines({ ...pro, features: pro.features.map((f) => f.featureKey === 'MAX_REVISIONS_PER_DAY' ? { ...f, featureValue: 12 } : f) }, 'vi-VN');
  const revisions = lines.included.find((line) => line.text.includes('chỉnh sửa bằng AI mỗi ngày'));
  assert.equal(revisions.vars.count, '12');
  assert.deepEqual(lines.notIncluded.map((line) => line.text), ['Tải template riêng từ PowerPoint']);
  const chars = lines.included.find((line) => line.text.includes('ký tự'));
  assert.equal(chars.vars.count, '100.000');
});

test('free plan: total allowance, no daily allowance', () => {
  const free = { code: 'FREE', billingCycle: 0, features: [{ featureKey: 'MAX_SLIDES_TOTAL', featureValue: 5 }, { featureKey: 'ALLOW_CUSTOM_TEMPLATE', featureValue: 0 }] };
  const lines = planFeatureLines(free);
  assert.equal(lines.included[0].text, 'Tổng cộng {{count}} bài trình chiếu');
  assert.equal(lines.notIncluded[0].text, 'Lượt tạo bài làm mới mỗi ngày');
});

test('unlimited daily allowance and unknown package', () => {
  const ultra = { code: 'ULTRA', features: [{ featureKey: 'MAX_SLIDES_PER_DAY', featureValue: UNLIMITED }, { featureKey: 'ALLOW_CUSTOM_TEMPLATE', featureValue: 1 }] };
  const lines = planFeatureLines(ultra);
  assert.equal(lines.included[0].text, 'Không giới hạn số bài mỗi ngày');
  assert.deepEqual(lines.notIncluded, []);
  assert.equal(planFeatureLines(null), null);
});

test('the pricing page reads the monthly package of a plan', () => {
  const yearly = { ...pro, id: 'p2', billingCycle: 1 };
  assert.equal(planPackageOf([yearly, pro], 'pro').id, 'p1');
  assert.equal(planPackageOf([yearly], 'pro').id, 'p2');
  assert.equal(planPackageOf([], 'pro'), null);
});
