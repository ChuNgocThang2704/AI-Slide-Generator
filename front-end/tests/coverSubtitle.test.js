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
