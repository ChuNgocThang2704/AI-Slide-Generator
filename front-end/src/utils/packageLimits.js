// Limits of a subscription plan (package features in subscription-service): editing them on the admin
// packages screen and describing them on the pricing page from the same values.

export const UNLIMITED = 999999;

// Display order on both screens. `min` mirrors the server rule: a cap on one deck needs at least 1, a usage
// counter may be 0 (feature off), a switch is 0 or 1.
export const LIMIT_FIELDS = [
  { key: 'MAX_SLIDES_TOTAL', label: 'Tổng số bài được tạo', min: 0 },
  { key: 'MAX_SLIDES_PER_DAY', label: 'Số bài được tạo mỗi ngày', min: 0 },
  { key: 'MAX_SLIDES_PER_DECK', label: 'Số slide tối đa mỗi bài', min: 1 },
  { key: 'MAX_IMAGES_PER_SLIDE', label: 'Số ảnh tối đa mỗi bài', min: 1 },
  { key: 'MAX_CHARS_PER_DECK', label: 'Số ký tự nội dung mỗi bài', min: 1 },
  { key: 'MAX_REVISIONS_PER_DAY', label: 'Lượt chỉnh sửa bằng AI mỗi ngày', min: 0 },
  { key: 'ALLOW_CUSTOM_TEMPLATE', label: 'Tải template riêng từ PowerPoint', switch: true },
];

const valuesOf = (subscriptionPackage) => Object.fromEntries(
  (subscriptionPackage?.features || [])
    .filter((feature) => feature && feature.featureKey)
    .map((feature) => [feature.featureKey, feature.featureValue])
);

/** The editable limits a package has, in display order, as form values (text for numbers, boolean for switches). */
export const limitFormOf = (subscriptionPackage) => {
  const values = valuesOf(subscriptionPackage);
  return Object.fromEntries(LIMIT_FIELDS
    .filter((field) => field.key in values)
    .map((field) => [field.key, field.switch ? Number(values[field.key]) === 1 : String(values[field.key] ?? '')]));
};

/**
 * The limits the admin changed, ready for the update request, or the first invalid field.
 * Returns { features } (possibly empty) or { error, key }.
 */
export const limitChanges = (form, subscriptionPackage) => {
  const values = valuesOf(subscriptionPackage);
  const features = {};
  for (const field of LIMIT_FIELDS) {
    if (!(field.key in (form || {}))) continue;
    let value;
    if (field.switch) {
      value = form[field.key] ? 1 : 0;
    } else {
      const text = String(form[field.key] ?? '').trim();
      value = Number(text);
      if (text === '' || !Number.isInteger(value) || value < field.min || value > UNLIMITED) {
        return { error: field.min > 0 ? 'Hạn mức phải là số nguyên từ 1 đến 999999' : 'Hạn mức phải là số nguyên từ 0 đến 999999', key: field.key };
      }
    }
    if (value !== Number(values[field.key])) features[field.key] = value;
  }
  return { features };
};

/** The monthly package of a plan, whose limits the pricing page describes (both cycles share them). */
export const planPackageOf = (packages, planId) => {
  const ofPlan = (packages || []).filter((item) => String(item?.code || '').toLowerCase() === planId);
  return ofPlan.find((item) => Number(item.billingCycle || 0) === 0) || ofPlan[0] || null;
};

const formatCount = (value, locale) => new Intl.NumberFormat(locale).format(value);

/**
 * Pricing-card lines for a plan from its configured limits: [{ text, vars }] to pass through tr().
 * Returns null when the package or its limits are unknown, so the page keeps its built-in text.
 */
export const planFeatureLines = (subscriptionPackage, locale = 'vi-VN') => {
  const values = valuesOf(subscriptionPackage);
  if (!Object.keys(values).length) return null;
  const has = (key) => Number.isFinite(Number(values[key])) && key in values;
  const n = (key) => Number(values[key]);
  const count = (key) => ({ count: formatCount(n(key), locale) });
  const included = [];
  const notIncluded = [];

  if (has('MAX_SLIDES_PER_DAY')) {
    included.push(n('MAX_SLIDES_PER_DAY') >= UNLIMITED
      ? { text: 'Không giới hạn số bài mỗi ngày' }
      : { text: 'Tối đa {{count}} bài trình chiếu / ngày', vars: count('MAX_SLIDES_PER_DAY') });
  }
  if (has('MAX_SLIDES_TOTAL')) {
    included.push({ text: 'Tổng cộng {{count}} bài trình chiếu', vars: count('MAX_SLIDES_TOTAL') });
  }
  if (has('MAX_SLIDES_PER_DECK')) included.push({ text: 'Tối đa {{count}} slide mỗi bài', vars: count('MAX_SLIDES_PER_DECK') });
  if (has('MAX_IMAGES_PER_SLIDE')) included.push({ text: 'Tối đa {{count}} hình ảnh mỗi bài', vars: count('MAX_IMAGES_PER_SLIDE') });
  if (has('MAX_CHARS_PER_DECK')) included.push({ text: 'Giới hạn {{count}} ký tự nội dung', vars: count('MAX_CHARS_PER_DECK') });
  if (has('MAX_REVISIONS_PER_DAY')) {
    if (n('MAX_REVISIONS_PER_DAY') > 0) {
      included.push({ text: '{{count}} lượt chỉnh sửa bằng AI mỗi ngày', vars: count('MAX_REVISIONS_PER_DAY') });
    } else {
      notIncluded.push({ text: 'Chỉnh sửa bằng AI' });
    }
  }
  included.push({ text: 'Toàn bộ 12 template thiết kế' });
  if (n('ALLOW_CUSTOM_TEMPLATE') === 1) included.push({ text: 'Tải template riêng từ PowerPoint' });
  included.push({ text: 'Chỉnh sửa slide tự do: văn bản, bố cục, biểu đồ, bảng' });
  included.push({ text: 'Xuất PDF và PPTX (PowerPoint)' });

  if (!has('MAX_SLIDES_PER_DAY')) notIncluded.unshift({ text: 'Lượt tạo bài làm mới mỗi ngày' });
  if (n('ALLOW_CUSTOM_TEMPLATE') !== 1) notIncluded.push({ text: 'Tải template riêng từ PowerPoint' });
  return { included, notIncluded };
};
