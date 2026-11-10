import test from 'node:test';
import assert from 'node:assert/strict';
import { generationMessage, generationStep } from '../src/utils/generationStages.js';

test('the step follows the AI service stages', () => {
  assert.equal(generationStep(5), 0);
  assert.equal(generationStep(29), 0);
  assert.equal(generationStep(30), 1);
  assert.equal(generationStep(65), 2);
  assert.equal(generationStep(75, true), 3);
  assert.equal(generationStep(92, true), 4);
});

test('the message names the stage, and errors win over the percent', () => {
  assert.equal(generationMessage(45, 'processing'), 'AI đang viết nội dung từng slide...');
  assert.equal(generationMessage(75, 'processing', true), 'Đang tạo hình minh họa...');
  assert.equal(generationMessage(75, 'failed'), 'Có lỗi xảy ra trong quá trình xử lý.');
});
