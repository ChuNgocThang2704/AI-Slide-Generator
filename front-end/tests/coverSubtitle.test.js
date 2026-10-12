import test from 'node:test';
import assert from 'node:assert/strict';
import { formatSlideDeck } from '../src/utils/slideMapping.js';

const deckWith = (subtitle) => formatSlideDeck([
  { id: 'c', pageIndex: 0, title: 'Chuẩn hóa Cơ sở Dữ liệu', layout: 'intro', bullets: [subtitle] },
  { id: 'b', pageIndex: 1, title: 'Phụ thuộc hàm', layout: 'text_only', bullets: ['X → Y'] },
], 'lecture', 'soft-blue')[0].subtitle;

test('a cover subtitle that previews the scope is kept as written', () => {
  assert.equal(deckWith('Khái niệm, phân loại và ví dụ'), 'Khái niệm, phân loại và ví dụ');
  assert.equal(deckWith('Đặt vấn đề – Dị thường · Phụ thuộc hàm: X → Y'), 'Đặt vấn đề – Dị thường · Phụ thuộc hàm: X → Y');
});

test('a definition put on the cover is still replaced', () => {
  assert.notEqual(deckWith('Định nghĩa: quá trình tổ chức dữ liệu để giảm dư thừa'), 'Định nghĩa: quá trình tổ chức dữ liệu để giảm dư thừa');
  assert.notEqual(deckWith('Chuẩn hóa: quá trình tổ chức dữ liệu'), 'Chuẩn hóa: quá trình tổ chức dữ liệu');
});

test('a cover title that wraps to three lines does not run into its subtitle', async () => {
  const { reflowSlideTemplate } = await import('../src/utils/slideElements.js');
  for (const theme of ['soft-blue', 'clean-white', 'modern-dark', 'gradient-border', 'royal-purple', 'editorial-paper']) {
    const cover = reflowSlideTemplate({
      id: 'c', type: 'title', title: 'Executive Overview: 2025 Performance Review',
      subtitle: '2025 Revenue Trajectory & Quarterly Growth · Customer Retention & Churn Optimization',
      bullets: ['2025 Revenue Trajectory & Quarterly Growth · Customer Retention & Churn Optimization'],
    }, theme);
    const title = cover.elements.find((el) => el.role === 'title');
    const body = cover.elements.find((el) => el.role === 'body');
    assert.ok(title.height >= Math.round(3 * title.style.fontSize * 1.1), `${theme}: title box holds three lines`);
    const apart = !body || body.y >= title.y + title.height || body.x >= title.x + title.width;
    assert.ok(apart, `${theme}: the subtitle box does not overlap the title box`);
  }
});
