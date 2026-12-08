import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequestQueue } from '../src/utils/requestQueue.js';

const tooMany = () => Object.assign(new Error('429'), { name: 'ApiError', status: 429 });

test('no more than the allowed number of requests run at once, and all of them finish in order', async () => {
  const queue = createRequestQueue({ concurrency: 4 });
  let running = 0;
  let most = 0;
  const results = await Promise.all(Array.from({ length: 35 }, (_, i) => queue(async () => {
    running += 1;
    most = Math.max(most, running);
    await new Promise((resolve) => setTimeout(resolve, 1));
    running -= 1;
    return i;
  })));
  assert.equal(most, 4);
  assert.deepEqual(results, Array.from({ length: 35 }, (_, i) => i));
});

test('a request refused for being too fast waits and is sent again', async () => {
  const waits = [];
  const queue = createRequestQueue({ retryDelays: [10, 20], wait: async (ms) => waits.push(ms) });
  let calls = 0;
  const value = await queue(async () => {
    calls += 1;
    if (calls < 3) throw tooMany();
    return 'ok';
  });
  assert.equal(value, 'ok');
  assert.deepEqual(waits, [10, 20]);
});

test('other errors, and a request refused too many times, are reported without blocking the queue', async () => {
  const queue = createRequestQueue({ concurrency: 1, retryDelays: [1], wait: async () => {} });
  await assert.rejects(queue(async () => { throw new Error('boom'); }), /boom/);
  await assert.rejects(queue(async () => { throw tooMany(); }), /429/);
  assert.equal(await queue(async () => 'still working'), 'still working');
});
