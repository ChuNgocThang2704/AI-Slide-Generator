import test from 'node:test';
import assert from 'node:assert/strict';
import {
  duplicateProjectName,
  filterProjectsByStatus,
  MAX_PROJECT_NAME_LENGTH,
  normalizeProjectName,
  projectNameError,
  projectStatusGroup,
  sortProjects,
} from '../src/utils/projectLibrary.js';

const projects = [
  { id: 'a', name: 'Bài 10', status: 1, createdAt: '2026-01-02T00:00:00Z', updatedAt: '2026-04-02T00:00:00Z' },
  { id: 'b', name: 'Bài 2', status: 'PROCESSING', createdAt: '2026-03-02T00:00:00Z', updatedAt: '2026-03-02T00:00:00Z' },
  { id: 'c', name: 'Bài mở đầu', status: 'FAILED', createdAt: '2026-02-02T00:00:00Z', updatedAt: '2026-05-02T00:00:00Z' },
];

test('project status combines persisted state with live generation progress', () => {
  assert.equal(projectStatusGroup(projects[0]), 'completed');
  assert.equal(projectStatusGroup(projects[1]), 'processing');
  assert.equal(projectStatusGroup(projects[1], { progress: 100, aiStatus: 'completed' }), 'completed');
  assert.equal(projectStatusGroup(projects[1], { projectStatus: 2 }), 'failed');
  assert.equal(projectStatusGroup(projects[1], { projectStatus: 2, aiStatus: 'cancelled' }), 'cancelled');
  assert.equal(projectStatusGroup(projects[2]), 'failed');
});

test('project filters leave the source list untouched', () => {
  assert.deepEqual(filterProjectsByStatus(projects, 'completed').map((project) => project.id), ['a']);
  assert.deepEqual(filterProjectsByStatus(projects, 'processing').map((project) => project.id), ['b']);
  assert.deepEqual(filterProjectsByStatus(projects, 'failed').map((project) => project.id), ['c']);
  assert.deepEqual(filterProjectsByStatus(projects, 'failed', { b: { projectStatus: 2, aiStatus: 'cancelled' } }).map((project) => project.id), ['b', 'c']);
  assert.deepEqual(filterProjectsByStatus(projects, 'all').map((project) => project.id), ['a', 'b', 'c']);
  assert.deepEqual(projects.map((project) => project.id), ['a', 'b', 'c']);
});

test('project sorting supports dates and human-friendly names without mutation', () => {
  assert.deepEqual(sortProjects(projects, 'updatedAt:desc').map((project) => project.id), ['c', 'a', 'b']);
  assert.deepEqual(sortProjects(projects, 'createdAt:asc').map((project) => project.id), ['a', 'c', 'b']);
  assert.deepEqual(sortProjects(projects, 'name:asc').map((project) => project.id), ['b', 'a', 'c']);
  assert.deepEqual(projects.map((project) => project.id), ['a', 'b', 'c']);
});

test('project names are normalized and validated before saving', () => {
  assert.equal(normalizeProjectName('  Bài   trình chiếu\n mới  '), 'Bài trình chiếu mới');
  assert.equal(projectNameError('   '), 'required');
  assert.equal(projectNameError('Tên hợp lệ'), null);
  assert.equal(projectNameError('a'.repeat(MAX_PROJECT_NAME_LENGTH + 1)), 'tooLong');
});

test('duplicate project names keep their suffix inside the name limit', () => {
  assert.equal(duplicateProjectName('Bài giới thiệu', 'Bản sao'), 'Bài giới thiệu - Bản sao');
  const longName = duplicateProjectName('a'.repeat(200), 'Copy');
  assert.equal(longName.length, MAX_PROJECT_NAME_LENGTH);
  assert.match(longName, / - Copy$/);
});
