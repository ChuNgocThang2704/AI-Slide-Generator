import test from 'node:test';
import assert from 'node:assert/strict';
import { MAX_TEMPLATE_SIZE, sortTemplates, validateTemplateFile } from '../src/utils/templateLibrary.js';

test('template upload validation accepts PPTX and POTX files', () => {
  assert.equal(validateTemplateFile({ name: 'lecture.PPTX', size: 1024 }), '');
  assert.equal(validateTemplateFile({ name: 'brand.potx', size: 1024 }), '');
});

test('template upload validation rejects unsupported and oversized files', () => {
  assert.equal(validateTemplateFile({ name: 'lecture.pdf', size: 1024 }), 'type');
  assert.equal(validateTemplateFile({ name: 'lecture.pptx', size: MAX_TEMPLATE_SIZE + 1 }), 'size');
});

test('built-in recommended sorting preserves catalog order', () => {
  const templates = [{ name: 'Zeta' }, { name: 'Alpha' }];
  assert.deepEqual(sortTemplates(templates, 'recommended', true), templates);
});

test('personal recommended sorting shows newest templates first', () => {
  const templates = [
    { name: 'Older', createdAt: '2025-01-01T00:00:00Z' },
    { name: 'Newest', createdAt: '2026-01-01T00:00:00Z' },
  ];
  assert.deepEqual(sortTemplates(templates, 'recommended', false).map((item) => item.name), ['Newest', 'Older']);
});

test('template sorting supports human-friendly names in both directions', () => {
  const templates = [{ name: 'Template 10' }, { name: 'template 2' }, { name: 'Alpha' }];
  assert.deepEqual(sortTemplates(templates, 'name:asc').map((item) => item.name), ['Alpha', 'template 2', 'Template 10']);
  assert.deepEqual(sortTemplates(templates, 'name:desc').map((item) => item.name), ['Template 10', 'template 2', 'Alpha']);
});
