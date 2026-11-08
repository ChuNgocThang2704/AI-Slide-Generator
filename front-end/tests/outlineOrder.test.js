import test from 'node:test';
import assert from 'node:assert/strict';
import { moveOutlineSlideTo } from '../src/utils/outlineOrder.js';

const deck = ['cover', 'a', 'b', 'c', 'closing'];

test('a slide dragged down or up lands in the gap it was dropped on', () => {
  assert.deepEqual(moveOutlineSlideTo(deck, 1, 4), ['cover', 'b', 'c', 'a', 'closing']);
  assert.deepEqual(moveOutlineSlideTo(deck, 3, 1), ['cover', 'c', 'a', 'b', 'closing']);
  assert.deepEqual(moveOutlineSlideTo(deck, 1, 3), ['cover', 'b', 'a', 'c', 'closing']);
});

test('the cover and the closing never move, and nothing passes them', () => {
  assert.equal(moveOutlineSlideTo(deck, 0, 3), deck);
  assert.equal(moveOutlineSlideTo(deck, 4, 1), deck);
  assert.deepEqual(moveOutlineSlideTo(deck, 2, 0), ['cover', 'b', 'a', 'c', 'closing']);
  assert.deepEqual(moveOutlineSlideTo(deck, 2, 9), ['cover', 'a', 'c', 'b', 'closing']);
});

test('dropping a slide beside itself changes nothing', () => {
  assert.equal(moveOutlineSlideTo(deck, 2, 2), deck);
  assert.equal(moveOutlineSlideTo(deck, 2, 3), deck);
});
