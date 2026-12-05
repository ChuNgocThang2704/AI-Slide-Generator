import test from 'node:test';
import assert from 'node:assert/strict';
import {
  normalizeTaskLogs,
  taskDuration,
} from '../src/utils/projectActivity.js';

test('normalizes task logs and marks active and failed steps', () => {
  const logs = normalizeTaskLogs([
    { id: 'success', taskType: 0, status: 2, startedAt: '2026-01-01T08:00:00Z' },
    { id: 'failed', taskType: 1, status: 3, startedAt: '2026-01-01T09:00:00Z', errorMessage: 'image failed' },
    { id: 'active', taskType: 0, status: 1, startedAt: '2026-01-01T10:00:00Z' },
  ]);

  assert.deepEqual(logs.map((item) => item.id), ['active', 'failed', 'success']);
  assert.equal(logs[0].active, true);
  assert.equal(logs[1].failed, true);
  assert.equal(logs[1].taskKey, 'Tạo hình ảnh');
});

test('calculates task duration', () => {
  assert.equal(taskDuration({ startedAt: '2026-01-01T08:00:00Z', completedAt: '2026-01-01T08:00:42Z' }), 42);
  assert.equal(taskDuration({ startedAt: '2026-01-01T08:00:00Z' }), null);
});
