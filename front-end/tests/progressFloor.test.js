import test from 'node:test';
import assert from 'node:assert/strict';
import { steadyProgress } from '../src/utils/progressFloor.js';

test('progress never drops within a run and starts over for the next one', () => {
  const ask = (progress, aiStatus = 'processing') => steadyProgress('p1', { progress, aiStatus }).progress;
  assert.equal(ask(40), 40);
  assert.equal(ask(0), 40);
  assert.equal(ask(55), 55);
  assert.equal(steadyProgress('p2', { progress: 10, aiStatus: 'processing' }).progress, 10);
  assert.equal(ask(0, 'failed'), 0);
  assert.equal(ask(10), 10);
});
