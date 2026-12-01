import test from 'node:test';
import assert from 'node:assert/strict';
import { DECK_PURPOSES, purposeOf, requestFor } from '../src/utils/deckPurpose.js';

test('automatic and teaching send the request as it is', () => {
  assert.equal(requestFor('  Tạo bài về mạng máy tính ', 'auto'), 'Tạo bài về mạng máy tính');
  assert.equal(requestFor('Tạo bài về mạng máy tính', 'teaching'), 'Tạo bài về mạng máy tính');
  assert.equal(purposeOf('auto').mode, 'auto');
  assert.equal(purposeOf('teaching').mode, 'lecture');
});

test('every other purpose is a presentation with a brief of its own', () => {
  const others = DECK_PURPOSES.filter((purpose) => !['auto', 'teaching'].includes(purpose.value));
  assert.equal(others.length, 3);
  assert.ok(others.every((purpose) => purpose.mode === 'presentation'));
  assert.equal(new Set(others.map((purpose) => requestFor('Tạo bài', purpose.value))).size, 3);
});

test('the brief follows the language of the request, so it cannot change the language of the deck', () => {
  assert.match(requestFor('Create slides about our warehouse app', 'product'), /Purpose: introduce/);
  assert.match(requestFor('Giới thiệu ứng dụng quản lý kho', 'product'), /Mục đích: giới thiệu/);
  assert.match(requestFor('bao cao doanh thu quy 3', 'report'), /Mục đích: bài báo cáo/);
});

test('an unknown purpose falls back to automatic and an empty request stays empty', () => {
  assert.equal(purposeOf('???').value, 'auto');
  assert.equal(requestFor('', 'report'), '');
});
