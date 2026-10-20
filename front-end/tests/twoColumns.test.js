import test from 'node:test';
import assert from 'node:assert/strict';
import { columnBulletsFromHtml, formatSlidePage, parseTwoColumns, toSlidePageUpdate } from '../src/utils/slideMapping.js';
import { createElementsFromSlide } from '../src/utils/slideElements.js';

test('column headings are read with the long dash and with the hyphen the AI service leaves', () => {
  const dash = parseTwoColumns(['Nên — a', 'Nên — b', 'Tránh — c']);
  assert.deepEqual(dash, [{ heading: 'Nên', points: ['a', 'b'] }, { heading: 'Tránh', points: ['c'] }]);
  const hyphen = parseTwoColumns(['Kênh bán - Omnichannel: tích hợp', 'Kênh bán - Loyalty: tăng 28%', 'Vận hành - Chuỗi cung ứng: tối ưu']);
  assert.deepEqual(hyphen.map((c) => [c.heading, c.points.length]), [['Kênh bán', 2], ['Vận hành', 1]]);
});

test('plain bullets become two unnamed columns, no invented headings', () => {
  const plain = parseTwoColumns(['Y tế - chẩn đoán', 'Giáo dục - cá nhân hóa', 'Tài chính - gian lận', 'Một dòng thường']);
  assert.deepEqual(plain.map((c) => c.heading), ['', '']);
  assert.equal(plain[0].points.length + plain[1].points.length, 4);
});

const columnPage = {
  id: 'p-cols',
  title: 'Phân mảnh ngang: cơ chế và phân loại',
  layout: 'split_columns',
  bullets: [
    'Cơ chế chung - Cắt hàng: dùng phép chọn theo vị từ',
    'Cơ chế chung - Bảo toàn cấu trúc: giữ mọi thuộc tính',
    'Phân loại - Nguyên thủy: vị từ trên chính quan hệ',
    'Phân loại - Dẫn xuất: vị từ qua khóa ngoại',
  ],
};

test('a two-column slide shows each heading once and starts the second group in the right column', () => {
  const slide = formatSlidePage(columnPage);
  assert.equal(slide.type, 'twoColumn');
  const body = createElementsFromSlide(slide, 'soft-blue').find((el) => el.type === 'text' && el.role === 'body');
  assert.equal(body.content.split('Cơ chế chung').length - 1, 1);
  assert.equal(body.content.split('Phân loại').length - 1, 1);
  assert.match(body.content, /slide-section-label slide-column-start">Phân loại</);
  assert.equal(body.style['--slide-cols'], 2);
});

test('a two-column slide keeps its "Heading — point" bullets when saved and its canvas when reopened', () => {
  const slide = formatSlidePage(columnPage);
  const shown = { ...slide, elements: createElementsFromSlide(slide, 'soft-blue') };
  const saved = toSlidePageUpdate(shown);
  assert.deepEqual(saved.bullets, columnPage.bullets.map((bullet) => bullet.replace(' - ', ' — ')));
  const reopened = formatSlidePage({ ...columnPage, bullets: saved.bullets, elements: saved.elements });
  assert.deepEqual(reopened.elements.map((el) => el.id), shown.elements.map((el) => el.id));
});

test('a two-column slide without headings still reads as before', () => {
  const plain = formatSlidePage({ ...columnPage, bullets: ['Một', 'Hai', 'Ba', 'Bốn'] });
  const body = createElementsFromSlide(plain, 'soft-blue').find((el) => el.type === 'text' && el.role === 'body');
  assert.doesNotMatch(body.content, /slide-section-label/);
  assert.equal(columnBulletsFromHtml(body.content), null);
});

test('a two-column body is sized for its longer column, so the right column is not cut off', () => {
  const page = {
    ...columnPage,
    bullets: [
      'Trái - Một: ngắn',
      'Phải - Hai: một ý khá dài để buộc cột phải cao hơn hẳn cột trái khi chia theo tiêu đề',
      'Phải - Ba: một ý khá dài nữa để buộc cột phải cao hơn hẳn cột trái khi chia theo tiêu đề',
      'Phải - Bốn: thêm một ý dài nữa để cột phải chắc chắn là cột cao hơn khi tính chiều cao',
      'Phải - Năm: và một ý dài cuối cùng để chiều cao của cột phải vượt xa cột bên trái',
    ],
  };
  const body = createElementsFromSlide(formatSlidePage(page), 'soft-blue').find((el) => el.type === 'text' && el.role === 'body');
  const balanced = createElementsFromSlide(formatSlidePage({ ...page, layout: 'text_only' }), 'soft-blue')
    .find((el) => el.type === 'text' && el.role === 'body');
  // Five long points in the right column need a smaller face than the same text left to balance itself.
  assert.ok(body.style.fontSize <= balanced.style.fontSize, `${body.style.fontSize} > ${balanced.style.fontSize}`);
  assert.ok(body.y + body.height <= 500);
});
