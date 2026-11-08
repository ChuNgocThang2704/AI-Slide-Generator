import test from 'node:test';
import assert from 'node:assert/strict';
import { backendLayoutToFrontend } from '../src/utils/slideMapping.js';

test('a summary of up to four points keeps the closing composition; a longer one becomes a content slide', () => {
  const page = { pageIndex: 5, layout: 'thankyou', pedagogicalRole: 'summary', title: 'Tổng kết', bullets: ['a', 'b', 'c', 'd'] };
  assert.equal(backendLayoutToFrontend(page), 'thankyou');
  assert.equal(backendLayoutToFrontend({ ...page, bullets: ['a', 'b', 'c', 'd', 'e'] }), 'content');
});

test('a short closing keeps the closing composition', () => {
  assert.equal(backendLayoutToFrontend({ pageIndex: 5, layout: 'thankyou', bullets: ['Cảm ơn quý vị', 'email@example.com'] }), 'thankyou');
  assert.equal(backendLayoutToFrontend({ pageIndex: 5, layout: 'thankyou', bullets: '["Cảm ơn"]' }), 'thankyou');
});

test('a closing in a card layout numbers its points, keeps every one, and sits below the title in every theme', async () => {
  const { reflowSlideTemplate } = await import('../src/utils/slideElements.js');
  const { ADAPTIVE_TEMPLATES } = await import('../src/utils/templateLayouts.js');
  const points = ['Thời gian: 1914–1918', 'Phạm vi: châu Âu và nhiều mặt trận', 'Hậu quả: hơn 15 triệu người chết'];
  for (const theme of ADAPTIVE_TEMPLATES) {
    for (const variant of ['closing-cards', 'closing-split']) {
      const slide = { id: 'c', type: 'thankyou', title: 'Tổng kết bài học', bullets: points, richText: { _layoutVariant: variant } };
      const { elements } = reflowSlideTemplate(slide, theme);
      const title = elements.find((el) => el.role === 'title');
      const body = elements.find((el) => el.role === 'body');
      assert.match(body.content, /class="[^"]*slide-takeaways/, `${theme} ${variant}`);
      points.forEach((point) => assert.ok(body.content.includes(point.split(':')[0]), `${theme} ${variant} keeps "${point}"`));
      assert.ok(body.style.fontSize >= 16, `${theme} ${variant} font ${body.style.fontSize}`);
      assert.ok(body.y + body.height <= 540 && title.y >= 0, `${theme} ${variant} stays on the slide`);
      const apart = title.x + title.width <= body.x || title.y + title.height <= body.y;
      assert.ok(apart, `${theme} ${variant} title and points do not overlap`);
    }
  }
});
